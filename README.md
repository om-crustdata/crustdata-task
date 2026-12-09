# ScrapeMart scraper (Crustdata Data Lab work trial)

Scrapes the ScrapeMart assessment marketplace challenge by challenge, saves every raw response,
parses each challenge into the upload format, and joins all challenges into one line per product.

## How to run

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt            # lockfile (pip freeze)
echo 'SCRAPEMART_URL=https://<your-instance>' > .env

python c01.py fetch --limit 5              # small test: pages 1-5 (default)
python c01.py fetch --limit 0              # every page; rerun the same command to resume
python c01.py parse                        # raw pages -> raw/practice/c01/c01.jsonl
python join.py                             # all challenges -> raw/practice/upload.jsonl
```

Add `--mode live` to every command for a live run. The code is identical; only the output folder changes.
Before a second live run of a challenge, delete `raw/live/<challenge>/` so old pages aren't reused.

### Where things go

| Path | What |
|---|---|
| `raw/<mode>/<challenge>/<key>.json` | raw response (URL, status, time, body), one file per page |
| `raw/<mode>/<challenge>/failed.jsonl` | requests that gave up after retries |
| `raw/<mode>/<challenge>/<challenge>.jsonl` | that challenge's products, in upload format |
| `raw/<mode>/upload.jsonl` | every challenge merged by product id: the file to upload |

## Layout

```
common/http.py    Client: 1 req/s rate limit, retry with backoff on 429/5xx/timeouts (honors Retry-After),
                  soft-block check, one session refresh on 401/403
common/store.py   atomic raw saves, resume (skip saved keys), failed.jsonl, upload-format writer
                  that asserts string ids, known field names only, each id once
common/parse.py   the brief's canonical forms: text cleanup (entities, mojibake, whitespace),
                  exact-decimal prices to minor units, ratings in tenths
c01.py            C01 Browse
join.py           merge per-challenge files into one record per product, report conflicting values
```

Design: fetch -> save raw -> parse -> join. Parsing never touches the network, so a parser fix
never means re-fetching. Unknown formats stop the parse with an assert instead of silently becoming null.

## Challenges

### C01 Browse (`/browse/`): done, live run complete

- Server-rendered HTML, no API behind it, no sign-in. `/browse/?page=N`, 100 cards per page, 1,021 pages.
- Fields from the list cards: `id` (from `li#p-<id>`, checked against the product link), `title`, `brand`
  ("Unbranded" -> null), `category` (slug from `data-category`), `seller_id` (from the seller link),
  `currency` + `price_minor` (symbol -> ISO code, exact decimal), `rating` (tenths), `review_count`.
- The product detail page only adds a free-text description (not an upload field), so it isn't fetched.
- Rate limit: `ratelimit-policy: 60;w=60`. Fetched at 1 req/s, about 17 minutes. One 429 in the live run,
  retried after backoff. No page-size parameter exists (`per_page`, `limit`, `page_size`, `size` all ignored).
- Live result: 102,040 cards -> 100,000 unique products, matching the site's own count.
  The 2,040 repeats were identical cards (adjacent pages overlap), no conflicting values, no sponsored items.
- 12,434 ids have 19 digits (over 2^53): ids are kept as strings everywhere.

### C02 Deals (`/deals/api/items`): done, live run complete

- JSON API behind `/deals/app.js` (protocol v2): base64 JSON rows with per-field encodings (hex ids and prices,
  base64 text, hex-ASCII currency), and a signed cursor chain that expires after ~10 minutes.
  The client re-encodes `next` (hex) and `nonce` (base64) to base64url for the next request. See `core-ideas.md`.
- Fields: `id`, `title`, `currency`, `price_minor`, `deal_price_minor`, `promo_text`.
- Live result: 500 pages, 10,000 unique deals in about 8.5 minutes. All 10,000 are C01 products, and title,
  currency and price match C01's live run for every one. Deal price is below the regular price for all.

### C03 Developer API (`/developers/`): done, live run complete

- Trap: the docs page (v1, "last updated March 2025") describes `/developers/api/v1/products` with an API key and
  per_page up to 100. v1 still answers, but with a `deprecation: true` header in a preview capped at 40 products:
  a retired interface, which earns nothing. Tested and kept in `tests/c03/test-c03-v1.py`.
- The site's own API explorer (`/developers/app.js` 2.4.1) uses v2: `/developers/api/v2/catalog?after=<cursor>`,
  header `X-Client: web/2.4.1`, session cookie from opening `/developers/explorer/`. 50 items/page (not adjustable),
  30 req/min per the `ratelimit-policy` header. On 401 the scraper re-opens the explorer; reruns resume from the
  last saved cursor while it is valid (~30 min).
- Fields: `id`, `sku`, `title`, `category`, `currency`, `price_minor`, `tags`. New vs C01/C02: `sku`, `tags`.
- Live result: 400 pages, 20,000 unique products, about 14 minutes. All are C01 products, and title, category,
  currency and price match C01's live run for all 20,000. SKU prefix matches category for all;
  19 SKUs are shared by two products (consistent with random 6-digit seller SKUs).

### C04 Local stores (`/stores/`): done, live run complete

- Flow from `/stores/shop.js`: select an area (`store_ctx` cookie) -> read the csrf token from the shop page ->
  `POST /stores/api/bootstrap` for a 5-minute `access_grant` cookie -> page `/stores/api/products` by `next_cursor`.
  On `401 grant_expired`/`missing_grant` the scraper bootstraps again and retries the same cursor.
- Areas are read from `/stores/` and scraped one after another. Fields: `id`, `title`, `currency`, `price_minor`,
  `store_stock` (`[{store_id, qty}]`, order served; qty 0 = sold out, kept).
- Live result: 3 x 167 pages, 10,000 products, no product in two areas. All are C01 products with matching
  title, currency and price.
- Live-run fix: the area-select request bypassed the rate-limited client; after Europe finished it got a 429 page
  without a csrf token and crashed. Fixed with a paced, 429-aware retry; the rerun skipped Europe (already complete).

### C05 Members, C06 Wholesale, C07 Clearance: done, live runs complete

See `core-ideas.md` for the full notes. In short:
- C05: form sign-in (hidden csrf input), sessions that end without warning (re-sign-in on bounce), 6 req/min per
  account -> requests rotate over 5 accounts. 5,015 catalog + all 400 archive items (bonus). "Members only" badge cards
  broke a naive selector; fixed in parse.
- C06: 20/page fixed, a 620-request allowance per live run where 503s count. Paced under the limit, waited Retry-After,
  resumed from cursors: 10,000 products in 522 requests.
- C07: honeypot cards hidden by a random per-page stylesheet; we run the CSS cascade per card (checked against headless
  Chromium on all 418 live pages: identical). 828 honeypots + 135 sponsored dropped; stale page-state JSON ignored;
  hidden "full catalog" export never fetched; last-chance via a browser-issued cf_clearance cookie.

## Observations

- Pages overlap: cards repeat across pages, so dedup by id is needed. Repeats are checked for identical values,
  and a differing repeat is reported, not silently dropped.
- Titles contain non-ASCII text (`東京`, `★Star★`, fullwidth letters, em dashes). They are kept exactly,
  with no Unicode normalization.
- Prices come in USD, EUR, GBP and JPY. JPY has no minor unit. C01's `¥` = JPY, confirmed by C02's explicit currency codes.

## Hypotheses that failed

- A page-size parameter to cut the request count: none is honored.
- The detail page holding extra fields for C01: it only has a description.

## Uncertain

- The mojibake and comma-decimal branches in `common/parse.py` follow the brief but saw no such values in C01.
- C01 cards have no `updated_at`, so the brief's newest-listing rule for repeated products can't be applied
  within C01. It wasn't needed, since all C01 repeats were identical.

## Tools and AI assistance

- Python 3.12: httpx (HTTP/2), selectolax (lexbor), orjson, python-dotenv. Chrome DevTools for inspection.
- Claude Code (Anthropic) was used throughout as a pair programmer: reading the brief into project notes,
  writing and reviewing the scripts, and checking outputs. I directed the approach, reviewed the code,
  and ran the live runs.

## Active hours

TODO: fill in before hand-in.
