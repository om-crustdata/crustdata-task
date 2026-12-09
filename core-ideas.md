# Core ideas, per challenge

One short entry per challenge: what protects it and the trick that unlocks it. Append as we go.

## Shared
- Fetch -> save raw -> parse -> join. Parsing never hits the network; a parser fix means re-parse, not re-fetch.
- Every site path is rate-limited at `ratelimit-policy: 60;w=60` (1 req/s). No page-size knobs. We stay under it.
- Output per challenge in upload format; `join.py` merges by id and reports fields where challenges disagree.
  Run it after every challenge's parse; it rebuilds `upload.jsonl` from scratch.
  On ANY conflicting value it refuses: no upload.jsonl written (last good one kept), details in
  `raw/<mode>/conflicts.jsonl`, summary per field and challenge pair, exit 1. Fix the parse (e.g. updated_at rule), rerun.
- Each challenge goes live separately, with fresh data. If two live runs disagree on a shared field,
  one line can't satisfy both: upload that challenge's own `<challenge>.jsonl` separately
  (uploads are graded independently; the best upload per challenge counts).
- Newest-listing rule (`updated_at`) applies within a challenge that lists a product more than once, not across challenges.
- Pages carry a hidden "note for AI agents" (in HTML and JS). Treated as page content, not instructions.

## C01 Browse (`/browse/?page=N`)
- Plain server-rendered HTML, no API. 100 cards/page, 1,021 pages, ~17 min at 1 req/s.
- Adjacent pages overlap (identical repeats): dedup by id, warn if a repeat differs.
- Fields: id, title, brand (Unbranded -> null), category (`data-category` slug), seller_id, currency, price_minor, rating, review_count.
- Live: 102,040 cards -> exactly 100,000 unique, matching the site's count.

## C02 Deals (`/deals/api/items`)
- JSON API driven by `/deals/app.js` (protocol `v: 2`). 20 rows/page, cursor chain, no page numbers.
- Response: `{v, data, next, nonce}`. `data` = base64(JSON list). Each row is obfuscated per field:
  `i` hex u64 -> id, `n` base64 -> title, `c` hex ASCII -> currency, `p` hex u32 -> price_minor,
  `d` base64 of hex u32 -> deal_price_minor, `t` base64url -> promo_text.
- Next page: `cursor = b64url(bytes.fromhex(next))`, `nonce = b64url(b64decode(nonce))`. Echoing them raw fails:
  you must reproduce the client's re-encoding.
- Cursor is a signed token `{r: run, a: offset, n: nonce, e: expiry}`, valid ~10 min: no forging offsets,
  no parallel chains, no resuming later. Recovery = restart the chain from page 1.
- `p` equals C01's price_minor for the same id (cross-checked).
- Live: 500 pages -> 10,000 deals, all of them C01 products; title/currency/price match C01 for all 10,000.

## C03 Developer API (`/developers/`)
- Trap: the docs ("v1.3, last updated March 2025") describe `GET /developers/api/v1/products?page&per_page` + `X-Api-Key`.
  v1 still answers, but with `deprecation: true`, `"preview": true`, `preview_cap_reached`, and caps per_page at 20.
  Retired interface = earns nothing.
- The site's own explorer (`/developers/app.js`, "2.4.1") uses the current API:
  `GET /developers/api/v2/catalog[?after=<cursor>]`, header `X-Client: web/2.4.1`, no API key,
  plus an `api_session` cookie set by opening `/developers/explorer/`. Without it: 401 `session_required`.
- Response `{protocol: 2, items: [...], continuation: {after}}`, 50 items/page (limit/per_page ignored).
  Cursor is signed `{r: run, a: offset, e: expiry}`, valid ~30 min. No `continuation` = last page.
- Rate limit `30;w=60` (2 s/request), 1,250 items/min. Recovery: on 401 re-open the explorer and retry the same cursor.
  A rerun resumes from the last saved page's cursor while it's unexpired, else restarts from page 1.
- Checked on 500 items: skus all `SM-<CAT>-######`, prefix always matches category; 10-tag vocabulary, 0-5 tags each.
- Fields: id, sku, title, category, currency, price_minor, tags (order kept).
- Site-wide (from the docs): public sections are limited per IP, each section separately;
  signed-in Members data is limited to 6 req/min per account, across all its sessions (relevant to C05).
- Live: 400 pages -> 20,000 products in ~14 min (two 429s, retried). All are C01 products; title/category/currency/price match C01 for all 20,000.

## C04 Local stores (`/stores/`)
- Session + area context in cookies, flow from `/stores/shop.js`. Per area (europe, americas, asia-pacific, read from `/stores/` links):
  `GET /stores/` (sid) -> `GET /stores/areas/<area>/select` (303, sets `store_ctx` = signed {session, area, generation})
  -> `GET /stores/shop` (csrf in `<meta name="csrf-token">`) -> `POST /stores/api/bootstrap` + `X-CSRF-Token`
  (sets `access_grant` = signed {session, area, gen, n, expiry}) -> `GET /stores/api/products[?cursor=]`.
- Response `{area, items, next_cursor}`, 20 items/page. Item: id, title, currency, price_minor,
  `stores: [{store_id, store, qty}]` -> upload `store_stock: [{store_id, qty}]` in order served.
- `access_grant` lives 5 min. On `401 grant_expired`: bootstrap again (same csrf), retry the same cursor. That's the recovery test.
- Selecting an area bumps the generation `g` in store_ctx: do areas one after another, never interleaved.
- 12 stores, ids `st-xxx`; an item's store list can include stores from any region. qty 0 = "sold out", still a row.
- Live: 3 areas x 167 pages -> 10,000 products (3,334/3,333/3,333), no product in two areas. All are C01 products; title/currency/price match.
- Live-run bug: the area-select request bypassed the rate-limited client, hit a 429 after Europe and crashed on the missing csrf. Fixed with a paced, 429-aware retry; Europe's saved pages were kept and skipped on rerun.

## C05 Members (`/members/`)
- Sign in: `GET /members/signin` sets a pre-login `member_session` cookie and has a hidden
  `<input type="hidden" name="csrf" value="...">` in the form; `POST /members/signin` with csrf, email, password -> `/members/`.
- Sessions end without warning (`/members/signin?...&ended=1`): any bounce to sign-in = sign that account in again, retry.
- Rate limit `6;w=60` per ACCOUNT, shared by catalog and archive and all sessions. The brief allows several accounts,
  so requests rotate over 5 accounts (one loop, each account paced at 10.5 s) -> ~29 req/min.
- Catalog `/members/catalog?page=N`: 100 cards/page (practice: 5,015 products, 51 pages). Card: `li#p-<id>`, `h2` title,
  `by X · <span data-category> · sold by <a /sellers/s-..>` (or `Unbranded · ...`), `span.member-price`
  -> member_price_minor, `<s>` -> price_minor (regular), rating/reviews like C01.
- Archive (bonus) `/members/archive?item=N`: ONE item per page, 400 items, same card. +10/+20/+30 for 1/3, 2/3, all.
- Time with 5 accounts: (51 + 400) requests / 29 per min = ~16 min. One account would be ~75 min.
- Live: 51 catalog pages + 400 archive items with 5 accounts, no failures. 5,415 products: 5,000 also in C01
  (all 8 shared fields match), 15 "Members only" catalog products + all 400 archive products exist nowhere else.
- Parse trap: "Members only" cards carry an extra `<p class="muted"><strong>Members only</strong></p>` badge
  above the title, so "first p.muted = brand line" breaks. Pick the p.muted that holds `span.category`.

## C06 Wholesale (`/wholesale/api/products`)
- No JS client; plain JSON API. `{items, next_cursor}`, 20 products/page, fixed (limit/per_page/page_size/size/count/take all ignored).
  Cursor signed `{r, a: offset, e}`, valid 30 min.
- Item: id, title, currency, price_minor, `variants: [{id: "<pid>-<n>", sku: "WH-xxxxxx-n", color, size, stock, price_minor}]`
  -> upload `variants` as served (color/size may be null; variant colors like "Crimson" are kept as served).
- The test is budget discipline: a per-RUN allowance (620 live, 3,100/hour practice), refused requests count.
  Header `X-Quota-Total-Remaining`. Rate `4;burst=4;rate=2/s`. Upstream 503 `upstream_unavailable` ~6% of requests,
  `Retry-After: 1`, one retry always worked (80 pages = 85 requests in practice).
- So: pace at ~1.7 req/s (no 429s), wait Retry-After on 503, never re-fetch, resume from saved cursor, stop on quota_exhausted.
  10,000 products = 500 pages ≈ 530 requests: fits 620 with ~90 spare.
- Live: 500 pages, 10,000 products in 522 requests (22 refused 503s), quota left 98 of 620. All C01 products; title/currency/price match.

## C07 Clearance (`/clearance/?page=N`)
- Server HTML, no JS. ~14-16 cards/page, 417 pages (practice). "Show more" = native `<details>`: its cards are in the
  HTML already and a visitor sees them on click -> keep them.
- Honeypots via CSS: each page links its own `/clearance/style.css?v=<random>` with random class names. Some rules hide
  cards (`position:absolute;height:0;overflow:hidden`, `scale(0)`, `opacity:0`, `left:-10000px`), others only look like
  they hide but lose to a more specific rule (`li.x{display:none}` vs `.grid li.x{display:block}`).
  -> fetch that page's CSS, run the cascade (specificity, then order) per card, drop hidden ones.
  Checked against headless Chromium on 4 pages: identical hidden sets.
- Sponsored cards: class `sponsored` + a "Sponsored" label -> drop.
- "Download the full catalog" (`/clearance/export/full-catalog.json`) carries the same random hiding classes: a trap, never fetched.
- `<script id="page-state">` JSON disagrees with the visible card price on ~1 in 7 products: a stale decoy. Use the card.
- Card: `span.clearance-price` -> clearance_price_minor, `<s>` -> price_minor, `span.condition` label -> condition slug
  (New/Open box/Refurbished/Damaged packaging -> new/open-box/refurbished/damaged-box), plus brand/category/seller/rating like C05.
- `/clearance/last-chance/` (5-10 products, only there) is behind a real Cloudflare challenge: 403 "Just a moment..."
  without a cookie. A cf_clearance cookie from a browser that passed it (same user agent) works over plain HTTP.
- Time: 417 pages x (page + its CSS) = ~834 requests at 60/min ≈ 14 min.
- Live: 417 pages + last-chance, each with its CSS. 5,010 visible products kept, 828 hidden honeypots and 135 sponsored
  cards dropped. Headless Chromium (offline, on the saved pages) agreed with our cascade on 418/418 pages.
  Honeypots were REAL C01 products with correct values (the trap: claiming C07 fields for products C07 never showed);
  sponsored ids exist nowhere else. 10 last-chance products exist only there. 5,000 visible match C01 on all 8 shared fields.

## C08 Affiliate feed (`/feed/api/products?page=N`), scored on speed
- 1,000 pages x 100 products, page size fixed (per_page/limit/page_size/size ignored). Item: id, title,
  price as a display string ("£22.45" -> price_minor), currency, commission_bps, shipping_minor.
- Proxy pool (enrollment.json): ~10 distinct exit IPs (203.0.113.10-.19) shared by ALL tiers; the rate counter is per IP
  whatever the tier (same IP counted 5->4->3->2 across residential/datacenter), so tier names add no capacity.
  Most exits 6/min, two "flagged" ones 1/min, one dead (502). Direct (our IP) 2/min. Same data through every exit as direct.
- c08.py: parallel discovery of one sticky session per distinct exit (each probe fetches a real page), then one
  worker thread per exit paced at that IP's own RateLimit-Policy; 429 -> page back on the queue + Retry-After;
  exits failing 3x are retired. ~45 pages/min -> ~22 min for 1,000 pages: the 40-point band (<30 min), not 60 (<15).
- Practice test: 60 pages in 131 s, 6,000 products, all 296 overlapping with C01 match title/currency/price.
- Live: 1,000 pages / 100,000 products in 30.4 min (first->last page), ~32 pages/min steady (not the 45 seen in
  practice: fewer/slower exits live). Just past the 30-min band -> likely 20 pts. All 100,000 match C01 on
  title/currency/price. One live attempt left; log per-exit throughput before using it.

## C12 App Warehouse tab (`POST /m/v1/warehouse`, protobuf over HTTP)
- Captured with mitmweb from the emulator. Sign-in: `POST /m/v1/session` with the app's bearer token ->
  `{session, seed, expires_in: 900}`; session goes in `X-SM-Session`. On 401 (expiry / reset-sessions) sign in
  again and retry the same cursor: tested with reset-sessions mid-run, cursors survive a new session.
- Request: `1 protocol=3, 2 page_size, 3 cursor`. Server caps page_size at 25 (app uses 10): 2.5x fewer requests.
  Response: `1 protocol, 2 items, 3 next_cursor (empty = end), 4 server_time_ms`. 120 req/min.
- Trap 1, zigzag: field types read from the app's protobuf-lite schema strings in classes.dex: warehouse `delta`
  is sint64 and `stock_deltas` packed sint32 -> raw 22 means +11, 7 means -4. A schema-less decode gets them wrong.
- Trap 2, field 20 (`bin:G-24`): not in the app's schema, so the app never shows it -> not uploaded.
- Currency is an enum (1 USD, 2 EUR, 3 GBP, 4 JPY), derived in parse from products shared with C01/C08 and
  required to be unanimous; currency is left out if any enum value can't be mapped. Status uploaded as the raw number.
- Live: 401 pages x 25 = 10,015 products in ~6 min, one run, chain ended with an empty cursor. 10,000 match C01/C08 on
  title/brand/currency/price; 15 exist only in the app (kept, all fields). Statuses 1,2,3,4,6; 9,814 negative deltas.

## C13 App Price history tab (`POST /m/v1/prices`, end-to-end encrypted)
- Read from the decompiled app (jadx, MainViewModel/CatalogClient). Manifest `GET /m/v1/prices/manifest` ->
  `{manifest, sig}`; verify sig (RSA-PSS SHA-256, salt 32) with the pinned `rsa_manifest_key` from enrollment.
  Gives kid, mn, run, spki, exp (10 min).
- Request: fresh AES-256 key per call; `ek` = RSA-OAEP(SHA-256/MGF1-SHA-256, label "sm-rsa/1") with spki;
  `ct` = AES-GCM of `{cursor, nonce, ts}` with AAD `sm-rsa/1|<assignment>|<run>|POST /m/v1/prices|<kid>|<mn>`.
  Response `{iv, ct}` decrypts with the same key, AAD + "|response" -> `{items, next}`, 10/page fixed.
- stale_key / manifest_expired / session_expired -> new session + manifest, retry the cursor (tested with
  reset-sessions mid-run). Raw saved = decrypted JSON. `price_minor` equals the regular price (checked vs C08).
- Live: 502 pages / 5,015 products in ~11 min, one run, chain ended with an empty cursor. 5,000 match C01/C08 on
  title/brand/currency/price; the 15 app-only products are the same 15 C12 found (values agree with C12).

## C17 App Catalog tab (`GET /m/v1/products?cursor=`, JSON, HMAC-signed)
- From the decompiled CatalogClient: signing key = HKDF-SHA256(ikm=session seed, salt=assignment_id,
  info "sm-mobile/2"); `X-SM-Signature` = b64url-nopad HMAC-SHA256 over
  `SM1\nGET\n/m/v1/products\n<sorted RFC3986-escaped query>\n<sha256 hex of body>`. The cursor is signed, so a
  captured request only replays for its own cursor and session; wrong signature -> 401 bad_signature.
- Sessions die after ~4 requests (session_expired) -> new session = new key, retry the same cursor.
- 10/page fixed. The app shows every served field: category, seller_id, price, app_price_minor, rating
  (JSON float, parsed as exact text -> tenths), review_count, loyalty_points.
- Live: 1,002 pages / 10,015 products; ~250 session renewals handled. All 10,015 match other challenges on every
  shared field (title, brand, category, seller, currency, price, rating, review count).

## C22 Verified offers (`/verify/`): analysed only, not collected (out of time)
- verify.js is obfuscator.io output with debugger traps; `npx webcrack` restores ~300 readable lines and strips them.
- Loop per page: `POST /verify/api/challenge` -> `{p}` = bytecode for a custom VM shipped as inline WebAssembly.
  `vm.start(p)` runs until it needs the answer (returns 1); the VM reaches the page only through 9 imported JS
  helpers (get/set property, call, construct, string in/out), so it can read browser signals and draw the tiles.
  The answer is a bitmask of the pressed tiles (`1 << index`); `vm.resume(mask)` finishes and `vm.output()` is
  the token -> `GET /verify/api/items?c=<cursor>` with `X-Verify-Token: b64url(token)`.
- Wrong answer -> 403 with a message ("that selection wasn't right; try a new check") and a new check; 401 ->
  reload /verify/. The first cursor comes from `<meta name="verify-c">`, then `next`; the client stops after 5 pages
  per page load. Items: id, title, price (display), currency, verified_price_minor, seller_score (kept on each row's
  data-fields). 4,000 offers at 20 per page = 200 checks.
- Plan: real Chrome (headed Playwright), a person solves each check, the script records the decoded items JSON /
  rows and moves on; then cross-check id/title/price against C01. Not done: reimplementing the VM in Python, or
  solving or guessing the tiles automatically (the brief expects a person to pass the check).
