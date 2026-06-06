"""Commerce routes: orders, payments, reviews, newsletter, contact.

Mounted under /api by including this router in server.py.
"""
import logging
import os
import random
import string
from datetime import datetime, timezone
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from motor.motor_asyncio import AsyncIOMotorDatabase

from auth_utils import get_current_user_payload
from commerce_models import (
    CheckoutRequest, CheckoutResponse, PaymentStatusResponse, Order, OrderLineItem,
    ReviewCreate, Review, ReviewListResponse,
    NewsletterSubscribe, NewsletterSubscriber,
    ContactMessageCreate, ContactMessage,
    PaymentTransaction,
    Address, AddressCreate,
    OrderStatusEvent, OrderStatusUpdate, TrackingResponse, TrackingTimelineStep,
    ALLOWED_ORDER_STATUSES, STATUS_TO_STEP,
)
from email_service import send_order_receipt, send_contact_acknowledgement

logger = logging.getLogger("abundant.commerce")

router = APIRouter()

FREE_SHIP_THRESHOLD = 49.0
STD_SHIPPING = 5.99
EXPRESS_SHIPPING = 12.99
TAX_RATE = 0.08


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _gen_order_number() -> str:
    suffix = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
    return f"AM-{suffix}"


async def _optional_user(request: Request) -> Optional[dict]:
    """Returns the JWT payload if a valid access cookie is present, else None."""
    try:
        from auth_utils import ACCESS_COOKIE, decode_token
        token = request.cookies.get(ACCESS_COOKIE)
        if not token:
            return None
        return decode_token(token)
    except Exception:
        return None


def get_db(request: Request) -> AsyncIOMotorDatabase:
    return request.app.state.db  # type: ignore[attr-defined]


# ============================ ORDERS / CHECKOUT ============================
@router.post("/checkout/session", response_model=CheckoutResponse)
async def create_checkout_session(payload: CheckoutRequest, request: Request):
    """Server-side priced checkout: looks up authoritative product prices, creates
    an order document + Stripe Checkout Session. Returns the URL to redirect."""
    db = get_db(request)

    # 1. Validate items + recompute totals from DB (NEVER trust frontend amounts)
    product_ids = [i.product_id for i in payload.items]
    products = {p["id"]: p async for p in db.products.find({"id": {"$in": product_ids}}, {"_id": 0})}
    if len(products) != len(set(product_ids)):
        raise HTTPException(400, "Some products in the cart are no longer available")

    line_items: List[OrderLineItem] = []
    subtotal = 0.0
    for itm in payload.items:
        p = products[itm.product_id]
        unit_price = float(p["sale_price"]) if (p.get("sale_price") and p["sale_price"] > 0) else float(p["price"])
        subtotal += unit_price * itm.qty
        line_items.append(OrderLineItem(
            product_id=p["id"],
            title=p["title"],
            image=(p.get("images") or [""])[0],
            unit_price=round(unit_price, 2),
            qty=itm.qty,
            variants=itm.variants or {},
            fulfillment_type=p.get("fulfillment_type", "warehouse"),
        ))

    if payload.shipping_method == "express":
        shipping_cost = EXPRESS_SHIPPING
    else:
        shipping_cost = 0.0 if subtotal >= FREE_SHIP_THRESHOLD else STD_SHIPPING
    tax = round(subtotal * TAX_RATE, 2)
    total = round(subtotal + shipping_cost + tax, 2)

    # 2. Resolve user (optional — guest checkout supported)
    user_payload = await _optional_user(request)
    user_id = user_payload.get("sub") if user_payload else None

    # 3. Create the order doc (status pending) with initial status_history entry
    order = Order(
        order_number=_gen_order_number(),
        user_id=user_id,
        email=payload.shipping_address.email,
        items=line_items,
        subtotal=round(subtotal, 2),
        shipping_cost=round(shipping_cost, 2),
        tax=tax,
        total=total,
        shipping_method=payload.shipping_method,
        shipping_address=payload.shipping_address,
        status_history=[OrderStatusEvent(status="pending", note="Order placed — awaiting payment")],
    )
    await db.orders.insert_one(order.model_dump())

    # 4. Create Stripe checkout session
    from emergentintegrations.payments.stripe.checkout import (
        StripeCheckout, CheckoutSessionRequest,
    )
    api_key = os.environ.get("STRIPE_API_KEY")
    if not api_key:
        raise HTTPException(500, "Stripe is not configured")

    origin = payload.origin_url.rstrip("/")
    success_url = f"{origin}/order-confirmation?session_id={{CHECKOUT_SESSION_ID}}"
    cancel_url = f"{origin}/checkout?cancelled=1"
    webhook_url = f"{str(request.base_url).rstrip('/')}/api/webhook/stripe"

    stripe = StripeCheckout(api_key=api_key, webhook_url=webhook_url)
    session_req = CheckoutSessionRequest(
        amount=float(total),
        currency="usd",
        success_url=success_url,
        cancel_url=cancel_url,
        metadata={
            "order_id": order.id,
            "order_number": order.order_number,
            "email": str(order.email),
            "user_id": user_id or "guest",
        },
    )
    session = await stripe.create_checkout_session(session_req)

    # 5. Persist payment_transactions entry + update order with session id
    txn = PaymentTransaction(
        session_id=session.session_id,
        order_id=order.id,
        user_email=str(order.email),
        amount=total,
        currency="usd",
        metadata={"order_number": order.order_number},
    )
    await db.payment_transactions.insert_one(txn.model_dump())
    await db.orders.update_one(
        {"id": order.id},
        {"$set": {"stripe_session_id": session.session_id, "updated_at": _now_iso()}},
    )

    return CheckoutResponse(
        url=session.url,
        session_id=session.session_id,
        order_id=order.id,
        order_number=order.order_number,
    )


@router.get("/checkout/status/{session_id}", response_model=PaymentStatusResponse)
async def get_checkout_status(session_id: str, request: Request):
    """Polled by the confirmation page until payment_status==paid (or expired)."""
    db = get_db(request)
    txn = await db.payment_transactions.find_one({"session_id": session_id}, {"_id": 0})
    if not txn:
        raise HTTPException(404, "Payment session not found")

    # If already final, just return current state — never reprocess
    if txn["payment_status"] in {"paid", "failed", "expired"}:
        order = await db.orders.find_one({"id": txn["order_id"]}, {"_id": 0})
        return PaymentStatusResponse(
            payment_status=txn["payment_status"],
            status=txn["payment_status"],
            order=Order(**order) if order else None,
        )

    from emergentintegrations.payments.stripe.checkout import StripeCheckout
    api_key = os.environ.get("STRIPE_API_KEY")
    webhook_url = f"{str(request.base_url).rstrip('/')}/api/webhook/stripe"
    stripe = StripeCheckout(api_key=api_key, webhook_url=webhook_url)
    status = await stripe.get_checkout_status(session_id)

    new_payment_status = status.payment_status  # "paid" | "unpaid" | ...
    new_status = status.status  # "complete" | "expired" | ...

    update = {"payment_status": new_payment_status, "updated_at": _now_iso()}
    await db.payment_transactions.update_one({"session_id": session_id}, {"$set": update})

    order_update = {"updated_at": _now_iso()}
    push_event = None
    if new_payment_status == "paid":
        order_update["status"] = "paid"
        order_update["payment_status"] = "paid"
        push_event = OrderStatusEvent(status="paid", note="Payment received — preparing your order").model_dump()
    elif new_status == "expired":
        order_update["status"] = "cancelled"
        order_update["payment_status"] = "expired"
        push_event = OrderStatusEvent(status="cancelled", note="Checkout session expired").model_dump()
    mongo_update = {"$set": order_update}
    if push_event:
        # Only append if we haven't already recorded this transition (idempotent)
        existing = await db.orders.find_one(
            {"id": txn["order_id"], "status_history.status": push_event["status"]},
            {"_id": 1},
        )
        if not existing:
            mongo_update["$push"] = {"status_history": push_event}
    await db.orders.update_one({"id": txn["order_id"]}, mongo_update)

    order = await db.orders.find_one({"id": txn["order_id"]}, {"_id": 0})

    # Send email receipt the first time the order transitions to paid
    if (
        order
        and new_payment_status == "paid"
        and not order.get("receipt_sent")
    ):
        try:
            sent = await send_order_receipt(str(order["email"]), order)
            if sent:
                await db.orders.update_one({"id": order["id"]}, {"$set": {"receipt_sent": True}})
        except Exception as e:  # noqa: BLE001
            logger.warning("Receipt email failed: %s", e)

    return PaymentStatusResponse(
        payment_status=new_payment_status,
        status=new_status,
        order=Order(**order) if order else None,
    )


@router.post("/webhook/stripe")
async def stripe_webhook(request: Request):
    """Stripe webhook — updates orders if not already finalised via polling."""
    db = get_db(request)
    from emergentintegrations.payments.stripe.checkout import StripeCheckout
    api_key = os.environ.get("STRIPE_API_KEY")
    webhook_url = f"{str(request.base_url).rstrip('/')}/api/webhook/stripe"
    stripe = StripeCheckout(api_key=api_key, webhook_url=webhook_url)
    body = await request.body()
    sig = request.headers.get("Stripe-Signature", "")
    try:
        evt = await stripe.handle_webhook(body, sig)
    except Exception as e:
        logger.warning("Stripe webhook failed: %s", e)
        raise HTTPException(400, "Invalid webhook")

    session_id = getattr(evt, "session_id", None)
    if not session_id:
        return {"ok": True}
    txn = await db.payment_transactions.find_one({"session_id": session_id})
    if not txn:
        return {"ok": True}
    # Idempotent: only update if not already paid
    if txn.get("payment_status") != "paid" and getattr(evt, "payment_status", None) == "paid":
        await db.payment_transactions.update_one(
            {"session_id": session_id},
            {"$set": {"payment_status": "paid", "updated_at": _now_iso()}},
        )
        existing_evt = await db.orders.find_one(
            {"id": txn["order_id"], "status_history.status": "paid"},
            {"_id": 1},
        )
        update_doc = {"$set": {"status": "paid", "payment_status": "paid", "updated_at": _now_iso()}}
        if not existing_evt:
            update_doc["$push"] = {"status_history": OrderStatusEvent(
                status="paid", note="Payment received — preparing your order"
            ).model_dump()}
        await db.orders.update_one({"id": txn["order_id"]}, update_doc)
    return {"ok": True}


# ============================ MY ORDERS ============================
@router.get("/orders/mine", response_model=List[Order])
async def my_orders(request: Request, user: dict = Depends(get_current_user_payload)):
    db = get_db(request)
    cursor = db.orders.find({"user_id": user["sub"]}, {"_id": 0}).sort([("created_at", -1)]).limit(100)
    return [Order(**doc) async for doc in cursor]


# ============================ TRACKING (public) ============================
TIMELINE_BLUEPRINT = [
    {"step": 1, "label": "Order Placed", "sub": "We got your order", "status": "pending"},
    {"step": 2, "label": "Processing", "sub": "Picking & packing", "status": "paid"},
    {"step": 3, "label": "Shipped", "sub": "On the way", "status": "shipped"},
    {"step": 4, "label": "Out for Delivery", "sub": "Arriving today", "status": "out_for_delivery"},
    {"step": 5, "label": "Delivered", "sub": "Enjoy your order!", "status": "delivered"},
]


def _build_timeline(order: dict) -> List[TrackingTimelineStep]:
    current_step = STATUS_TO_STEP.get(order.get("status", "pending"), 1)
    if order.get("status") == "cancelled":
        current_step = 0
    history = order.get("status_history") or []
    # Map status → first ISO time we saw that status
    status_at = {}
    for ev in history:
        if ev["status"] not in status_at:
            status_at[ev["status"]] = ev.get("at")
    steps: List[TrackingTimelineStep] = []
    for s in TIMELINE_BLUEPRINT:
        steps.append(TrackingTimelineStep(
            step=s["step"],
            label=s["label"],
            sub=s["sub"],
            reached=s["step"] <= current_step,
            at=status_at.get(s["status"]),
        ))
    return steps


@router.get("/orders/track", response_model=TrackingResponse)
async def track_order(request: Request, order_number: str = Query(..., min_length=3, max_length=32), email: str = Query(..., min_length=3, max_length=200)):
    """Public order tracking — match order_number (case-insensitive) + email."""
    db = get_db(request)
    on = order_number.strip().upper()
    em = email.strip().lower()
    order = await db.orders.find_one(
        {"order_number": on, "email": {"$regex": f"^{em}$", "$options": "i"}},
        {"_id": 0},
    )
    if not order:
        raise HTTPException(404, "We couldn't find an order matching that number and email")

    current_step = STATUS_TO_STEP.get(order.get("status", "pending"), 1)
    history_models = [OrderStatusEvent(**ev) for ev in (order.get("status_history") or [])]
    latest_note = history_models[-1].note if history_models else ""

    return TrackingResponse(
        order_number=order["order_number"],
        email=order["email"],
        placed_at=order["created_at"],
        status=order.get("status", "pending"),
        current_step=current_step,
        eta=order.get("eta"),
        tracking_carrier=order.get("tracking_carrier"),
        tracking_code=order.get("tracking_code"),
        shipping_method=order.get("shipping_method", "standard"),
        total=order.get("total", 0),
        items=[OrderLineItem(**it) for it in order.get("items", [])],
        timeline=_build_timeline(order),
        history=history_models,
        latest_note=latest_note,
    )


# ============================ REVIEWS ============================
@router.get("/products/{product_id}/reviews", response_model=ReviewListResponse)
async def list_reviews(product_id: str, request: Request, page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=50)):
    db = get_db(request)
    query = {"product_id": product_id}
    total = await db.reviews.count_documents(query)
    cursor = db.reviews.find(query, {"_id": 0}).sort([("created_at", -1)]).skip((page - 1) * page_size).limit(page_size)
    items = [Review(**doc) async for doc in cursor]
    # Aggregate distribution + avg
    dist = {str(i): 0 for i in range(1, 6)}
    avg = 0.0
    if total > 0:
        pipeline = [
            {"$match": query},
            {"$group": {"_id": "$rating", "count": {"$sum": 1}}},
        ]
        async for row in db.reviews.aggregate(pipeline):
            dist[str(row["_id"])] = row["count"]
        # Re-fetch all ratings to compute mean (cheaper than another aggregation for small N)
        sum_r = sum(int(k) * v for k, v in dist.items())
        avg = round(sum_r / total, 2)
    return ReviewListResponse(items=items, total=total, avg_rating=avg, distribution=dist)


@router.post("/products/{product_id}/reviews", response_model=Review)
async def create_review(product_id: str, payload: ReviewCreate, request: Request, user: dict = Depends(get_current_user_payload)):
    db = get_db(request)
    product = await db.products.find_one({"id": product_id}, {"_id": 0})
    if not product:
        raise HTTPException(404, "Product not found")
    # Prevent duplicate review per user/product (update if exists)
    existing = await db.reviews.find_one({"product_id": product_id, "user_id": user["sub"]})
    if existing:
        await db.reviews.update_one(
            {"id": existing["id"]},
            {"$set": {
                "rating": payload.rating,
                "title": payload.title,
                "body": payload.body,
                "created_at": _now_iso(),
            }},
        )
        updated = await db.reviews.find_one({"id": existing["id"]}, {"_id": 0})
        await _recompute_product_rating(db, product_id)
        return Review(**updated)
    # Fetch reviewer name
    u = await db.users.find_one({"id": user["sub"]}, {"_id": 0, "name": 1})
    review = Review(
        product_id=product_id,
        user_id=user["sub"],
        user_name=(u or {}).get("name", "Customer"),
        rating=payload.rating,
        title=payload.title,
        body=payload.body,
    )
    await db.reviews.insert_one(review.model_dump())
    await _recompute_product_rating(db, product_id)
    return review


async def _recompute_product_rating(db, product_id: str):
    pipeline = [
        {"$match": {"product_id": product_id}},
        {"$group": {"_id": None, "avg": {"$avg": "$rating"}, "count": {"$sum": 1}}},
    ]
    async for row in db.reviews.aggregate(pipeline):
        await db.products.update_one(
            {"id": product_id},
            {"$set": {
                "rating": round(float(row.get("avg") or 0), 2),
                "review_count": int(row.get("count") or 0),
                "updated_at": _now_iso(),
            }},
        )
        return


# ============================ NEWSLETTER ============================
@router.post("/newsletter/subscribe", response_model=NewsletterSubscriber)
async def newsletter_subscribe(payload: NewsletterSubscribe, request: Request):
    db = get_db(request)
    existing = await db.newsletter_subscribers.find_one({"email": str(payload.email).lower()})
    if existing:
        return NewsletterSubscriber(**{**existing, "id": existing.get("id"), "_id": None})  # noqa: E501
    sub = NewsletterSubscriber(email=str(payload.email).lower(), source=payload.source)
    await db.newsletter_subscribers.insert_one(sub.model_dump())
    return sub


# ============================ CONTACT ============================
@router.post("/contact", response_model=ContactMessage)
async def contact_send(payload: ContactMessageCreate, request: Request):
    db = get_db(request)
    msg = ContactMessage(**payload.model_dump())
    await db.contact_messages.insert_one(msg.model_dump())
    # Fire-and-forget ack email (no-op if RESEND_API_KEY missing)
    try:
        await send_contact_acknowledgement(str(msg.email), msg.name)
    except Exception:  # noqa: BLE001
        pass
    return msg


# ============================ ADDRESS BOOK ============================
@router.get("/account/addresses", response_model=List[Address])
async def list_addresses(request: Request, user: dict = Depends(get_current_user_payload)):
    db = get_db(request)
    cursor = db.addresses.find({"user_id": user["sub"]}, {"_id": 0}).sort([("is_default", -1), ("created_at", -1)])
    return [Address(**doc) async for doc in cursor]


@router.post("/account/addresses", response_model=Address)
async def create_address(payload: AddressCreate, request: Request, user: dict = Depends(get_current_user_payload)):
    db = get_db(request)
    # If first address or marked default, set default and unset others
    count = await db.addresses.count_documents({"user_id": user["sub"]})
    is_default = payload.is_default or count == 0
    if is_default:
        await db.addresses.update_many({"user_id": user["sub"]}, {"$set": {"is_default": False}})
    payload_dict = payload.model_dump()
    payload_dict["is_default"] = is_default
    addr = Address(**payload_dict, user_id=user["sub"])
    await db.addresses.insert_one(addr.model_dump())
    return addr


@router.put("/account/addresses/{address_id}", response_model=Address)
async def update_address(address_id: str, payload: AddressCreate, request: Request, user: dict = Depends(get_current_user_payload)):
    db = get_db(request)
    existing = await db.addresses.find_one({"id": address_id, "user_id": user["sub"]}, {"_id": 0})
    if not existing:
        raise HTTPException(404, "Address not found")
    if payload.is_default and not existing.get("is_default"):
        await db.addresses.update_many({"user_id": user["sub"]}, {"$set": {"is_default": False}})
    updated = {**existing, **payload.model_dump(), "is_default": payload.is_default or existing.get("is_default", False)}
    await db.addresses.update_one({"id": address_id, "user_id": user["sub"]}, {"$set": updated})
    fresh = await db.addresses.find_one({"id": address_id}, {"_id": 0})
    return Address(**fresh)


@router.delete("/account/addresses/{address_id}")
async def delete_address(address_id: str, request: Request, user: dict = Depends(get_current_user_payload)):
    db = get_db(request)
    result = await db.addresses.delete_one({"id": address_id, "user_id": user["sub"]})
    if result.deleted_count == 0:
        raise HTTPException(404, "Address not found")
    return {"ok": True}


# ============================ PAYMENT METHODS (Stripe SetupIntent stub) ============================
@router.get("/account/payment-methods")
async def list_payment_methods(request: Request, user: dict = Depends(get_current_user_payload)):
    db = get_db(request)
    cursor = db.payment_methods.find({"user_id": user["sub"]}, {"_id": 0}).sort([("is_default", -1), ("created_at", -1)])
    return [doc async for doc in cursor]


@router.post("/account/payment-methods/setup")
async def create_setup_session(request: Request, user: dict = Depends(get_current_user_payload)):
    """Creates a Stripe Checkout in setup mode to securely capture & store a card.

    NOTE: stub returns a placeholder URL — full integration requires Stripe Customer + SetupIntent,
    which would be wired here once the live keys are available. For now this lets the UI flow.
    """
    body = await request.json() if request.headers.get("content-length") else {}
    origin = (body or {}).get("origin_url", "").rstrip("/") or "https://example.com"
    return {
        "url": f"{origin}/account/payment?setup=pending",
        "status": "stub",
        "message": "Stripe SetupIntent flow will be enabled once production keys are configured.",
    }


# ============================ ADMIN: subscribers & messages ============================
def _require_admin(user: dict):
    if user.get("role") != "admin":
        raise HTTPException(403, "Admin only")


@router.get("/admin/newsletter-subscribers", response_model=List[NewsletterSubscriber])
async def admin_list_subscribers(request: Request, user: dict = Depends(get_current_user_payload)):
    _require_admin(user)
    db = get_db(request)
    cursor = db.newsletter_subscribers.find({}, {"_id": 0}).sort([("created_at", -1)]).limit(500)
    return [NewsletterSubscriber(**doc) async for doc in cursor]


@router.get("/admin/contact-messages", response_model=List[ContactMessage])
async def admin_list_contact_messages(request: Request, user: dict = Depends(get_current_user_payload)):
    _require_admin(user)
    db = get_db(request)
    cursor = db.contact_messages.find({}, {"_id": 0}).sort([("created_at", -1)]).limit(500)
    return [ContactMessage(**doc) async for doc in cursor]


@router.get("/admin/orders", response_model=List[Order])
async def admin_list_orders(request: Request, user: dict = Depends(get_current_user_payload)):
    _require_admin(user)
    db = get_db(request)
    cursor = db.orders.find({}, {"_id": 0}).sort([("created_at", -1)]).limit(500)
    return [Order(**doc) async for doc in cursor]


@router.patch("/admin/orders/{order_id}/status", response_model=Order)
async def admin_update_order_status(order_id: str, payload: OrderStatusUpdate, request: Request, user: dict = Depends(get_current_user_payload)):
    """Advance an order through its lifecycle. Appends to status_history,
    auto-sets shipped_at / delivered_at, optionally stores tracking info."""
    _require_admin(user)
    if payload.status not in ALLOWED_ORDER_STATUSES:
        raise HTTPException(400, f"Invalid status. Allowed: {', '.join(ALLOWED_ORDER_STATUSES)}")
    db = get_db(request)
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(404, "Order not found")

    now = _now_iso()
    set_fields = {"status": payload.status, "updated_at": now}
    if payload.tracking_carrier is not None:
        set_fields["tracking_carrier"] = payload.tracking_carrier
    if payload.tracking_code is not None:
        set_fields["tracking_code"] = payload.tracking_code
    if payload.eta is not None:
        set_fields["eta"] = payload.eta
    if payload.status == "shipped" and not order.get("shipped_at"):
        set_fields["shipped_at"] = now
    if payload.status == "delivered" and not order.get("delivered_at"):
        set_fields["delivered_at"] = now
    if payload.status == "cancelled":
        set_fields["payment_status"] = order.get("payment_status", "initiated")

    note = (payload.note or "").strip() or _default_status_note(payload.status)
    event = OrderStatusEvent(status=payload.status, note=note, at=now).model_dump()
    await db.orders.update_one(
        {"id": order_id},
        {"$set": set_fields, "$push": {"status_history": event}},
    )
    fresh = await db.orders.find_one({"id": order_id}, {"_id": 0})
    return Order(**fresh)


def _default_status_note(status: str) -> str:
    return {
        "pending": "Order placed — awaiting payment",
        "paid": "Payment received — preparing your order",
        "shipped": "Your order has shipped",
        "out_for_delivery": "Out for delivery — arriving today",
        "delivered": "Delivered. Thank you!",
        "cancelled": "Order cancelled",
    }.get(status, status)

