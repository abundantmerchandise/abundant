"""Resend email helper. Sends transactional emails non-blocking via asyncio.to_thread.

If RESEND_API_KEY is not set, sending is a no-op (logged), so the platform still works
without a real API key during development.
"""
import asyncio
import logging
import os
from typing import List

logger = logging.getLogger("abundant.email")


def _build_order_html(order: dict, *, brand_color: str = "#E8621A") -> str:
    items_rows = []
    for it in order.get("items", []):
        items_rows.append(
            f"""<tr>
              <td style="padding:12px 0;border-bottom:1px solid #eee;font-size:14px;color:#1a1a2e;">
                {it.get('title','')}<br/>
                <span style="font-size:11px;color:#888;">Qty {it.get('qty',1)}</span>
              </td>
              <td style="padding:12px 0;border-bottom:1px solid #eee;font-size:14px;color:#1a1a2e;text-align:right;font-weight:600;">
                ${(float(it.get('unit_price',0)) * int(it.get('qty',1))):.2f}
              </td>
            </tr>"""
        )
    addr = order.get("shipping_address", {})
    return f"""<!doctype html>
<html><body style="margin:0;padding:0;background:#f6f6f7;font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;">
  <table role="presentation" cellpadding="0" cellspacing="0" width="100%" style="background:#f6f6f7;padding:32px 0;">
    <tr><td align="center">
      <table role="presentation" cellpadding="0" cellspacing="0" width="600" style="background:#fff;border-radius:12px;overflow:hidden;border:1px solid #eee;">
        <tr><td style="padding:24px;background:{brand_color};color:#fff;">
          <p style="margin:0;font-size:11px;letter-spacing:2px;text-transform:uppercase;font-weight:700;">Abundant Merchandise</p>
          <h1 style="margin:8px 0 0;font-size:24px;font-weight:700;">Thanks for your order!</h1>
          <p style="margin:8px 0 0;font-size:14px;color:rgba(255,255,255,0.9);">Order #{order.get('order_number','')}</p>
        </td></tr>
        <tr><td style="padding:24px;">
          <p style="margin:0 0 16px;color:#1a1a2e;font-size:14px;line-height:1.6;">
            Hi {addr.get('first_name','there')}, we&rsquo;ve received your order and it&rsquo;s being prepared. You&rsquo;ll get another email when it ships.
          </p>
          <table role="presentation" cellpadding="0" cellspacing="0" width="100%">
            {''.join(items_rows)}
          </table>
          <table role="presentation" cellpadding="0" cellspacing="0" width="100%" style="margin-top:16px;">
            <tr><td style="font-size:13px;color:#666;padding:4px 0;">Subtotal</td><td style="font-size:13px;color:#1a1a2e;padding:4px 0;text-align:right;">${order.get('subtotal',0):.2f}</td></tr>
            <tr><td style="font-size:13px;color:#666;padding:4px 0;">Shipping</td><td style="font-size:13px;color:#1a1a2e;padding:4px 0;text-align:right;">${order.get('shipping_cost',0):.2f}</td></tr>
            <tr><td style="font-size:13px;color:#666;padding:4px 0;">Tax</td><td style="font-size:13px;color:#1a1a2e;padding:4px 0;text-align:right;">${order.get('tax',0):.2f}</td></tr>
            <tr><td style="font-size:15px;color:#1a1a2e;padding:12px 0 0;border-top:2px solid #1a1a2e;font-weight:700;">Total paid</td><td style="font-size:18px;color:#1a1a2e;padding:12px 0 0;text-align:right;font-weight:700;border-top:2px solid #1a1a2e;">${order.get('total',0):.2f}</td></tr>
          </table>
          <div style="margin-top:24px;padding-top:24px;border-top:1px solid #eee;">
            <p style="margin:0 0 4px;font-size:11px;letter-spacing:2px;text-transform:uppercase;color:#888;font-weight:700;">Shipping to</p>
            <p style="margin:0;font-size:14px;color:#1a1a2e;line-height:1.5;">
              {addr.get('first_name','')} {addr.get('last_name','')}<br/>
              {addr.get('address1','')}{('<br/>' + addr.get('address2','')) if addr.get('address2') else ''}<br/>
              {addr.get('city','')}, {addr.get('state','')} {addr.get('zip','')}<br/>
              {addr.get('country','United States')}
            </p>
          </div>
        </td></tr>
        <tr><td style="padding:16px 24px;background:#fafafa;font-size:11px;color:#888;text-align:center;">
          Questions? Reply to this email or visit our help center.<br/>
          &copy; 2026 Abundant Merchandise. All rights reserved.
        </td></tr>
      </table>
    </td></tr>
  </table>
</body></html>"""


async def send_order_receipt(to_email: str, order: dict) -> bool:
    """Send an HTML receipt for a paid order. Returns True if sent; False if skipped."""
    api_key = os.environ.get("RESEND_API_KEY", "").strip()
    sender = os.environ.get("SENDER_EMAIL", "onboarding@resend.dev")
    if not api_key:
        logger.info("RESEND_API_KEY not set — skipping order receipt to %s (order %s)", to_email, order.get("order_number"))
        return False
    try:
        import resend  # local import to avoid module load if not used
        resend.api_key = api_key
        params = {
            "from": sender,
            "to": [to_email],
            "subject": f"Order confirmed · #{order.get('order_number','')}",
            "html": _build_order_html(order),
        }
        result = await asyncio.to_thread(resend.Emails.send, params)
        logger.info("Order receipt sent to %s, email_id=%s", to_email, (result or {}).get("id"))
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning("Failed to send order receipt to %s: %s", to_email, e)
        return False


async def send_contact_acknowledgement(to_email: str, name: str) -> bool:
    api_key = os.environ.get("RESEND_API_KEY", "").strip()
    sender = os.environ.get("SENDER_EMAIL", "onboarding@resend.dev")
    if not api_key:
        return False
    try:
        import resend
        resend.api_key = api_key
        params = {
            "from": sender,
            "to": [to_email],
            "subject": "We received your message — Abundant Merchandise",
            "html": f"""<p>Hi {name},</p><p>Thanks for reaching out! A human will reply within 1 business hour.</p><p>— Abundant Merchandise Team</p>""",
        }
        await asyncio.to_thread(resend.Emails.send, params)
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning("Contact ack failed: %s", e)
        return False
