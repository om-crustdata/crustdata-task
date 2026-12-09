# Crustdata work trial: ScrapeMart scraper

Source of truth: `docs/Instructions · Scraping assessment.pdf` (the brief; it says it is accurate even where ScrapeMart's own pages are stale). If this file and the PDF disagree, the PDF wins. Tell me.

## Context
- One-day work trial (9 Dec 2026, IST) for Crustdata's Data Lab team. I'm Om; you're helping me build it.
- Target: **ScrapeMart**, a fictional marketplace with synthetic data, built only for this test. My instance only. Hosts and tokens live in `.env` / `enrollment.json` (both gitignored): `SCRAPEMART_URL`, `BUSINESS_URL` (C16), `CANDIDATE_URL`, proxy pool address/user/password, candidate token, enrollment code.
- 22 independent **challenges** (site sections + 3 Android app tabs). Each holds **part** of each product. Goal: collect as much of the catalog as possible, as correctly as possible, **join the parts by product ID into one record per product**.
- Some products appear in only one place: collect them too, with every field available.
- **Sponsored placements are ads, not products. Leave them out.** A challenge whose upload includes one can't be complete.
- What counts is what ScrapeMart **shows visitors** (browser or app). Completion is judged only from uploaded data.
- Deliverables: private GitHub repo (git bundle) + README, uploads, final submit, 15-min presentation with live demo at 22:30 IST. Hand-in deadline: 22:00 IST.

## Scope rules (hard)
- In scope: my ScrapeMart, ScrapeMart Business (C16), the proxy pool, the Android app, my candidate page. Everything else is out: other hosts, other candidates' sandboxes, hosting infrastructure, denial of service.
- Respect rate limits. Never commit secrets (enrollment code, tokens, proxy password, candidate token). `.env` and `enrollment.json` stay gitignored.
- **One challenge at a time.** Never run scrapers for several challenges concurrently, in practice or live. Let one finish before starting the next. Go Live on one challenge at a time and scrape nothing else while its scraper runs.

## Practice vs live
- Flow: Enroll → **Practice** (fixed data, no clock) → **Go Live** (fresh data + clock) → run scraper **unchanged** → Upload → Final submit.
- Practice data never changes. Build and debug against it. Going live replaces it with fresh data and starts a clock (30+ min; **90 min for C08**; up to **4 h for C18**). When the clock ends the challenge's pages/APIs return errors until "Back to Practice" restores the same practice data.
- **Go Live limits: twice per challenge, once for C18.** Can't go live if the assessment would end before the run. **Never press Go Live (or call `POST /api/candidate/runs`) without my explicit OK.** Confirm the scraper is tested on practice first.
- Live runs test recovery: sessions, access grants and links can expire mid-run. Handle expiry by re-authenticating, not by failing.
- `POST /api/candidate/reset-sessions` ends every session (data unchanged). Useful for testing recovery.
- Pages and APIs may be "incomplete or out of date". Retired interfaces that still answer **earn nothing**; use the current pages/API a challenge serves.

## Challenges
Paths are on ScrapeMart unless noted. Points in parentheses.

| ID | Where | Pts | Note |
|----|-------|-----|------|
| C01 | /browse/ | 30 | |
| C02 | /deals/ | 20 | |
| C03 | /developers/ | 30 | |
| C04 | /stores/ | 40 | |
| C05 | /members/ | 40 (+30 bonus) | sign-up + email confirm via mailbox; optional member-only archive: +10 for 1/3, +20 for 2/3, +30 for all |
| C06 | /wholesale/ | 40 | |
| C07 | /clearance/ | 30 | |
| C08 | /feed/ | 60 | affiliate feed, scored by **speed** (below) |
| C09 | /flash/ | 40 | JS client |
| C10 | /search/ | 50 | JS client, collects browser signals |
| C12 | app: Warehouse tab | 60 | Android |
| C13 | app: Price history tab | 60 | Android |
| C14 | /picks/ | 50 | JS client |
| C15 | /watch/ | 60 | JS client |
| C16 | ScrapeMart Business (`BUSINESS_URL`, `/business/`) | 60 | separate host/port |
| C17 | app: Catalog tab | 50 | Android |
| C18 | /partners/ | 50 | partner sync API with version change (below) |
| C20 | /listings/ | 60 | scored by share of correct values |
| C21 | /compare/ | 50 | |
| C22 | /verify/ | 100 | JS client + visual check per page |

Total 980 (+30 C05 bonus). Which challenge holds which field is for me to find out.

### Special challenges
- **C05 members:** several accounts allowed. Each confirms email; mail lands in the candidate-page mailbox (`GET /api/candidate/mailbox`), no real email is sent.
- **C08 feed:** `GET /feed/api/products?page=N` → 100 products/page, no sign-in. Score: **60 pts if the whole feed is served within 15 min of the first product, 40 within 30, 20 if complete within the run, else 0.** The proxy pool reaches **only** this feed. Proxy username: `user[-tier-datacenter|residential|mobile][-session-ID]`. No session = random exit per request/CONNECT tunnel; session = sticky. Responses carry `X-Proxy-Exit-IP`. This is the one place pool use is clearly allowed. Still no DoS: pace requests sensibly, and don't start the run until I say so (clock matters).
- **C18 partners:** `/partners/` documents a sync API + reference client. Keep a **local copy of listings**. At an unannounced point in the live run the API moves to a new version; a changelog describes it; listings change (new revisions, withdrawn, new). Practice never changes. Poll for the change, re-sync after it. Upload state **after** the change, **excluding withdrawn** listings. There are 3 h after the change. Only one live attempt, so test the version-switch handling carefully against the docs.
- **Android app (C12, C13, C17):** download from ScrapeMart's "Get the app" page (`/app/`); needs Android 10+ emulator/device; sign in with ScrapeMart address + enrollment code (page also shows an adb sign-in link). On an emulator `localhost` is the emulator itself. The network protocol is the exercise. Decompiling, instrumenting, patching, re-signing, emulators and rooted devices are allowed; the app doesn't check root/debugger/Play Integrity. Tools: mitmproxy, frida, objection, jadx, apktool, blackboxprotobuf.
- **JS-client pages (C09, C10, C14, C15, C22):** data is only usable through the behavior of the page's own JS client. Allowed: drive a real browser, instrument/reuse shipped code, or reimplement the protocol. Tested with **current desktop Chrome**. C10 collects browser signals (UA, platform, vendor, languages, CPU count, touch points, `navigator.webdriver`, timezone, screen/window size, color depth, pixel ratio, feature list, WebGL vendor/renderer/max texture, canvas digest), sent only to my ScrapeMart. C22 shows a short **visual check before each page** (a person is expected to pass it) and reads UA, platform, languages, CPU, screen, timezone, `webdriver` flag, and how long the check took. I only need to be a browser a person could plausibly use; I don't need to imitate a specific person. Don't pretend to be something else, and tell me before automating the visual check.

## Field formats (upload schema)
Upload names exactly as below. **Omit fields not collected.** Each product once. IDs are **strings**; some exceed 2^53, so never parse as numbers (also beware `float`/JSON number/CSV scientific notation; `listing_url` keeps the exact ID).

| Field | Type / format |
|-------|---------------|
| id | string |
| title | string, exact text, HTML entities decoded, **don't trim/re-case/Unicode-normalize** (see text rules; titles not unique) |
| brand | string or null (null when "Unbranded") |
| category | slug, e.g. `kitchen` (not display name) |
| seller_id | e.g. `s-0a1b2c3d` |
| currency | ISO 4217 |
| price_minor, deal_price_minor, member_price_minor, clearance_price_minor, flash_price_minor, business_price_minor, app_price_minor, lowest_offer_minor, shipping_minor | integer, minor units (cents for USD/EUR/GBP, whole yen for JPY). `$1,234.56` → 123456, `¥1,234` → 1234. `shipping_minor` = 0 for free shipping |
| list_price_minor | integer or null (null if not on sale) |
| rating | integer or null, tenths of a star (4.3 → 43); null if no reviews |
| review_count | integer, 0 if none |
| promo_text, editor_review | string, exact text |
| sku | seller SKU string |
| tags | array of strings, order served, may be empty |
| store_stock | array of `{"store_id": str, "qty": int}`, order served |
| variants | array of `{"id","sku","color","size","stock","price_minor"}`, order served; color/size may be null |
| condition | `new` \| `open-box` \| `refurbished` \| `damaged-box` (shown as New / Open box / Refurbished / Damaged packaging) |
| commission_bps | integer (1% = 100) |
| units_left, sold_last_30d, watchers, min_order_qty, loyalty_points, offer_count | integer counts as shown |
| status | integer numeric code, **including codes with no name** |
| stock_deltas | array of integers, order served, may be empty |
| warehouses | array of `{"warehouse_id","on_hand","delta"}` integers, order served, delta may be negative |
| price_history | array of `{"days_ago","price_minor"}` integers, order served |
| partner_listing | object `{"partner_sku": str, "price_minor": int, "rev": int}`, the listing's **current** revision |
| gtin | string or null, GTIN-13: exactly 13 digits, valid GS1 check digit, leading zeros kept (`0012345678905`) |
| weight_g | integer or null, whole grams |
| dimensions_mm | array of 3 ints or null, `[length, width, height]` in the order the listing gives them |
| color | string or null, from the color list |
| material | string or null, from the material list |
| country_of_origin | string or null, ISO alpha-2 from the country list |
| release_date | string or null, `YYYY-MM-DD` |
| warranty_months | integer or null, one of 0, 3, 6, 12, 18, 24, 36, 60 (0 = no warranty) |

Upload line example: `{"id": "1000013716", "title": "Ωmega Kettle", "price_minor": 4999, "member_price_minor": 4599, "weight_g": 1250}`

### Products listed more than once
Some products have multiple listings (one or more sellers). **Per field**, use the product's **newest listing** (latest `updated_at`, compared as points in time, so normalize timezones). If that listing has no value for the field, fall back to the next newest listing that has one; if none, `null`. "No value" = empty, `-`, `N/A`, `null` (any case), and a GTIN with a wrong check digit.

### Canonical forms (normalize exactly; every value has exactly one valid reading)
- **Units/rounding:** 1 kg = 1000 g, 1 lb = 453.59237 g, 1 oz = 28.349523125 g; 1 cm = 10 mm, 1 in = 25.4 mm; 1 year = 12 months. Convert the **exact decimal** shown (use `decimal.Decimal`, never float), then **round half up** (123.5 → 124, 123.49 → 123).
- **Text:** decode HTML character refs (`&eacute;`, `&#233;`, `&#xE9;`, `&nbsp;`). **Mojibake:** if every char of a value is ≤ U+00FF, at least one is non-ASCII, and the chars read as bytes are valid UTF-8, decode as UTF-8 (`Ã©` → `é`); otherwise leave it. Strip spaces/tabs/NBSP around a value; collapse runs of spaces inside a name to one space.
- **Numbers:** decimal separator `.` or `,`. Thousands may be grouped by spaces/NBSP, or by `,`/`.` when the other is the decimal separator. A lone `.` or `,` never groups thousands.
- **GTIN:** strip spaces/hyphens, left-pad to 13 digits, verify GS1 check digit (invalid → no value).
- **Dates:** no time of day → that calendar date. Year-first = Y-M-D. Dots (`05.03.2020`) = D.M.Y. Slashes with year last = D/M/Y or M/D/Y, only when both readings agree or one is impossible. With a time of day (UTC offset, zone, or Unix timestamp) → an instant: upload its **calendar date in UTC**.
- **Colors:** black, white, gray (also grey), silver, gold, red, orange, yellow, green, blue, navy (also navy blue), purple, pink, brown, beige. Upload the canonical name; matching ignores case, spaces, hyphens, underscores.
- **Materials:** aluminum (also aluminium), steel, stainless-steel (also stainless), iron, plastic, wood (also wooden), bamboo, glass, ceramic (also ceramics), cotton, wool, leather, silicone, rubber, paper. Same loose matching.
- **Countries (alpha-2):** US United States, CN China, DE Germany, JP Japan, GB United Kingdom, FR France, IT Italy, VN Vietnam, IN India, MX Mexico, KR South Korea, TW Taiwan, PL Poland, CZ Czechia, ES Spain, NL Netherlands, SE Sweden, CA Canada, BR Brazil, TR Türkiye, CH Switzerland, PT Portugal. May appear as English or native name, alpha-2/alpha-3 code (`DE`, `DEU`), "Made in X", or misspelled. A misspelling is within 2 edits of exactly one country's name and ≥ 2 edits farther from every other.
- **CSV caveat:** spreadsheet-exported CSVs show long IDs in scientific notation and GTINs without leading zeros. Recover the exact ID from `listing_url`.

## Uploading
- Candidate page → Uploads tab, or API with `Authorization: Bearer <candidate token>` (from `enrollment.json`). Up to **20 accepted uploads**.
- Output: **JSONL**, one product per line, plain or zstd, ≤ 1 GiB. **One file covers every challenge**: no challenge field, no per-challenge uploads. One line per product with all fields from any challenge; the grader maps values to challenges.
- Each upload is graded **independently** (best upload per challenge counts); one challenge's values in different uploads are **not** combined. So a final upload must contain everything I want credit for.
- Repo: `git bundle create repo.bundle --all`. Commit a lockfile (or container recipe) so it runs, plus the README.
- API: `POST /api/candidate/uploads` (returns upload addresses for output + repo and the submit path), `POST /api/candidate/uploads/{id}/submit` (format check), `GET/POST /api/candidate/runs` (`{"challenge":"C04"}` = go live), `POST /api/candidate/practice` (back to practice), `GET /api/candidate/mailbox`, `POST /api/candidate/reset-sessions`. Upload URLs expire after 1 h.
- The check covers format only: valid JSON, string `id`, known field names, each product once, products exist on ScrapeMart, repo is a git bundle. Values are graded privately; no grade is shown.
- **Never upload or press Final Submit / Give Up without my explicit OK** (both are final).
- `validate.py` must enforce: string ids, known field names only, no duplicate ids, no sponsored items, canonical forms, GTIN check digits.

## Scoring (shapes priorities)
- **Complete** (full points): every product the challenge served in one of my live runs, with every field it holds correct. **Partial** (half): some correct values from the challenge (e.g. first page), from any run. **None** otherwise.
- Values only count for products the challenge served me through its **current** pages/API in that run.
- **C08**: speed (above). **C20**: share of values correct: 60 pts all, 40 for ≥ 99%, 20 for ≥ 90%.
- Best run per challenge, best upload per challenge. Approach (browser, protocol, app automation) scores the same; any language is fine.
- Priority order: get a correct first page for every challenge (half points), then completeness, then speed (C08).

## Approach
- **API-first.** Before parsing HTML, find the JSON/protobuf API behind the page (DevTools Network, initiator stack). Parse HTML only if there's no API.
- **Plain HTTP by default** (httpx / curl_cffi). Replicate auth, cookies and signatures in Python. Use Playwright **only** as a fallback: to get cookies/tokens or to call the site's own JS signer, then hand off to httpx. JS-client pages (C09/C10/C14/C15/C22) may need the real browser.
- **Fetch → save raw → parse → join → validate.** Save every successful response to disk before parsing, so a parser bug never means re-fetching.
- **Resumable:** skip IDs whose raw file already exists. Atomic writes (tmp + `os.replace`). Log failures to `failed.jsonl`.
- **Never save signatures or short-lived tokens.** Sign at the moment a request is sent. On a 401/403, expiry or restart, get a fresh session.
- **Keep practice and live data separate:** `raw/practice/<challenge>/` vs `raw/live/<challenge>/` (raw pages + `<challenge>.jsonl` in upload format; `join.py` writes `raw/<mode>/upload.jsonl`). Delete `raw/live/<challenge>/` before a second live run. Nothing hardcoded from practice data (IDs, counts, tokens): live data is fresh.
- **Keep raw values, normalize in one place** (`join.py`/a `normalize.py`), so rule fixes never need a re-fetch. Save `updated_at` and listing/seller info with every partial record, since multi-listing resolution depends on it.
- **Watch for accuracy traps:** soft blocks (200 with fake or empty data), honeypot/hidden items, sponsored placements, CSS/font tricks, different formats and IDs across challenges, pagination drift, duplicates, unicode/whitespace/mojibake, stale pages. Cross-check fields across challenges, and spot-check against what the browser visibly shows.

## Planned structure (helpers NOT built yet — build only when needed, keep it minimal)
```
common/http.py      # shared client: rate limiter, retry/backoff on 429/5xx/timeouts, honor Retry-After, log status
common/store.py     # raw save (atomic), done(id), failed.jsonl
challenges/<name>.py  # discover() -> ids, fetch(id) -> raw, parse(raw) -> partial record
run.py              # python run.py <challenge> --mode practice|live [--limit N]
join.py             # merge partial records by normalized product ID -> one record per product (newest-listing-per-field rule)
validate.py         # check against the upload schema + sanity checks (no dup IDs, plausible values, orphan count)
NOTES.md            # timestamped log of approaches tried (becomes the presentation)
README.md           # required: see below
```

## core-ideas.md (keep it updated)
- `core-ideas.md` in the root holds one concise entry per challenge: the protection and the trick that unlocks it (protocol, encodings, cursor/session rules, quirks, cross-checks).
- Append or update the entry whenever a challenge's logic is figured out or changes. Keep it short; it feeds the README and the presentation.

## README requirements (keep notes as I go, in NOTES.md)
How to run; how each challenge was collected; what I observed; hypotheses that failed; what remains uncertain; tools and AI assistance used (Claude Code); **active hours**; tools/proxy usage. Commit a lockfile (`requirements.txt`/`uv.lock`).

## Environment (Python 3.12 venv at `.venv`)
- Python: httpx[http2], curl_cffi, requests, playwright (+chromium), selectolax, parsel, orjson, aiolimiter, tenacity, polars, pandas, duckdb, pydantic, protobuf, grpcio-tools, bbpb (`import blackboxprotobuf`), python-dotenv, rich
- CLI (pipx): mitmproxy, frida-tools, objection
- System: node (`npx webcrack`), jq, protoc, jadx, apktool. No poppler/pdftotext; to read PDFs use macOS PDFKit via a small `swift` script.
- Ask before installing anything new.

## Don'ts
- **Don't hit endpoints repeatedly while testing.** Fetch a sample once, save it, then build and debug parsers against the saved files. Default `--limit` to something small (e.g. 5) during development. Ask before any full run.
- **No production-style code.** No frameworks, queues, DB servers, class hierarchies or heavy abstraction. Short, flat, readable scripts I can explain line by line.
- Don't brute-force or retry blindly: 401/403 → refresh the session; 404 → log and skip.
- Don't run challenges concurrently, and don't use parallel sessions or IP tricks to get around rate limits. The only sanctioned proxy use is the pool on C08.
- Don't guess the upload format. It's in this file / `docs/`; if unclear, ask me.
- Don't include sponsored placements in output.
- Don't parse IDs as numbers, don't float-convert prices, don't Unicode-normalize or trim titles beyond the stated rules.
- Don't press Go Live, upload, Final Submit or Give Up without my explicit OK.
- Don't change working challenge code after going live, except to fix a bug I've approved.
