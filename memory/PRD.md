# Abundant Merchandise — PRD

## Original Problem Statement
Continuation of an existing e-commerce build (GitHub: `daigenius/Abdnt-Merch-Emergent`).
Build a polished Overstock/Wayfair-style store with full cart/checkout/orders/reviews flow.

## Tech Stack
- **Frontend**: React 18 + React Router + Tailwind + shadcn/ui + lucide-react + sonner + axios
- **Backend**: FastAPI + Motor (MongoDB) + JWT (localStorage Bearer)
- **Payments**: Stripe Checkout (hosted) via emergentintegrations
- **State**: React Context (`AuthContext`, `CartContext`, `WishlistContext`)
- **Persistence**: MongoDB (orders, reviews, subscribers, contact) + localStorage (cart, wishlist, JWT)

## Implemented (Iterations 1–5)

### Iteration 1 (carried over)
JWT auth, product catalog, admin CRUD, Home/Shop/Category/PDP/Login/Register/Account/Admin pages, layout.

### Iteration 2 — Cart, Checkout, Wishlist
CartContext + slide-in CartDrawer (qty controls, promo input, free-shipping progress, upsell row), /cart, /checkout (initial UI-only mock), /order-confirmation, WishlistContext + /wishlist + nav badges.

### Iteration 3 — Homepage, Navigation, Static Pages, Catalog
FlashSale (countdown + scroll), TopBrands carousel, Testimonials, Newsletter banner. Desktop MegaMenuBar + Mobile bottom nav (5 tabs + fullscreen search). /about, /contact, /faq, /shipping, /track. Catalog 69 → 91 products evenly across 8 categories.

### Iteration 4–5 — Real integrations & filters (2026-01-06)
- **Stripe Checkout (hosted)**: POST /api/checkout/session creates Order + payment_transactions, redirects to Stripe; /api/checkout/status/{session_id} polled by confirmation page; /api/webhook/stripe idempotent webhook handler. PayPal/Apple/Google remain UI-only mocks.
- **Backend persistence**: `orders`, `payment_transactions`, `reviews`, `newsletter_subscribers`, `contact_messages` MongoDB collections + indexes.
- **Reviews**: Auth-gated POST /api/products/{id}/reviews (1-5 stars + title + body). GET returns items + distribution + avg_rating; product rating/review_count auto-recomputed. Unique per (product, user) — second submit updates.
- **Advanced filters** on /shop: color, size, min_rating (4+/3+ buttons), on-sale toggle; GET /api/products/facets returns per-category distinct colors/sizes/brands. Filter chips for each active filter.
- **Newsletter** POST /api/newsletter/subscribe + idempotent on email.
- **Contact** POST /api/contact stores messages.
- **My Orders** at /account/orders — lists user's orders from GET /api/orders/mine, status badge, track CTA.
- **Subcategory rename**: tools-auto → automotive.
- **Auth migration**: JWT now returned in login/register response body and stored in localStorage; axios interceptor attaches `Authorization: Bearer` (resolves k8s ingress CORS `*` + credentials cookie issue).

## Testing
- iteration_5.json — **frontend 100% on tested critical paths**; backend skipped per request (40/40 from iter_4).
- iteration_1.json (2026-02 fork) — **backend 14/14 + frontend Profile/MyOrders flows 100%** for Profile + Track link fix.
- All 13 scenarios verified end-to-end including Stripe redirect to checkout.stripe.com, review upsert idempotency, advanced filter URL writes, and confirmation page graceful error handling.

## Iteration 6 — Account Profile + MyOrders link fix (2026-02-06)
- **Backend**: `PATCH /api/auth/profile` (update display name) and `POST /api/auth/change-password` (verify current, enforce ≥8 chars, reject same-as-current). Models `ProfileUpdate` and `PasswordChange` added to `models.py`.
- **Frontend**: New `/app/frontend/src/pages/Profile.jsx` mounted at `/account/profile` — name form + password form with toasts and full data-testid coverage.
- **Bug fix**: `MyOrders.jsx` track links now use `?o=<order_number>&e=<email>` to match `Track.jsx` expectations (was previously `?order=`). Uses `useAuth()` to source the email.
- Tests: `/app/backend/tests/test_profile_password.py` (14 pytest cases) added by testing agent.

## Iteration 7 — Search Enhancements (P5) + Quick View Modal (P6) (2026-02-06)
- **P5 Search**: Results count, `<mark>` highlight of matched terms, inline X clear + "Clear search" link, dedicated no-results empty state w/ Clear/Browse-all CTAs.
- **P6 Quick View Modal**: Hover-revealed "Quick view" button → shadcn Dialog (2-col grid w/ image thumbs, title/rating/price, description, variant selectors, qty stepper, Add to cart, "View full details" link). Fetches `/api/products/{id}` on demand. Add-to-cart closes modal + opens drawer.
- Tests: `/app/backend/tests/test_search_quickview.py` (9 pytest, 100% pass). Frontend 100%.

## Iteration 8 — UX polish + Discovery (2026-02-06)
- **Quick View parity**: pre-selects first option of each variant group on open (matches PDP); guard with `toast.error` if any variant unset.
- **Touch-device fallback**: Quick View button always visible on `<md` + `@media(hover:none)`.
- **ScrollToTop** (`/app/frontend/src/components/ScrollToTop.jsx`): mounted inside `<BrowserRouter>`; resets `window.scrollY=0` on every route change.
- **Navbar Search Autocomplete** (`SearchAutocomplete.jsx`):
  - 250ms debounce → `/api/products?q=…&page_size=6`
  - Mini-card results with thumb, brand, title, sale/regular price; "See all results" footer link → `/shop?q=…`
  - Closes on outside click, Esc, route change
- **Trending Searches**: new `GET /api/search/trending?limit=8` (MongoDB aggregation over brand + tags). Shown as chip row when input focused but query <2 chars.
- **Keyboard navigation** for autocomplete (`forwardRef` + `useImperativeHandle`):
  - ↑/↓ cycles trending chips OR product results (wraps)
  - Enter picks; chip → `/shop?q=<term>`, product → PDP
  - Active item highlighted (brand-orange chip / brand-50 row) + auto-scrolls into view
- **Recently Viewed Rail** (`/app/frontend/src/components/product/RecentlyViewedRail.jsx`):
  - `useRecentlyViewed` hook stores last 12 product IDs in localStorage (cross-tab synced via `storage` event)
  - Tracked from PDP load + Quick View open
  - New backend `GET /api/products/by-ids?ids=a,b,c` returns products preserving input order
  - Mounted on Home ("Pick up where you left off"), Cart ("You might still like"), and PDP (compact variant; excludes current product)
  - Horizontally scrollable, snap-x; includes Clear button + Quick View support per card
- **Cart Drawer Recently Viewed mini-rail** (inside `CartDrawer.jsx`):
  - 3-column compact grid w/ thumb + title + price + Add button
  - Shown both in empty state and below line items (excludes products already in cart)

## Credentials (`/app/memory/test_credentials.md`)
- Admin: `admin@abundant.com` / `Admin@12345`
- Customer: `user@demo.com` / `User@123`
- Stripe test card: `4242 4242 4242 4242`, any future date, any CVC.

## Open Backlog / Polish
- **Email receipts (Resend)** — waiting on user API key, do not start until requested
- Per-page `<title>` tags (react-helmet or document.title side-effect)
- Real PayPal / Apple Pay / Google Pay
- Order persistence webhook (webhook tested; real Stripe webhook URL needs registration in dashboard for production)
- Real track-order timeline (currently mock)
- Admin UI for subscribers + contact messages (currently store-only)
- Per-product variant SKUs (currently single SKU per product)
- Address book + saved payment methods
- Quick View: require all variant groups selected before Add to cart (parity with PDP)
- Quick View: touch-device fallback (button currently only visible on hover)
