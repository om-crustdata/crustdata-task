# Crustdata work trial: ScrapeMart scraper

## Context
- One-day work trial (9 Dec 2026, IST) for Crustdata's Data Lab team. I'm Om; you're helping me build it.
- Target: **ScrapeMart**, a fictional marketplace built only for this test. My instance only, URL is on my candidate page.
- Split into independent **challenges** (site sections / app tabs), each protected differently: sessions & cookies, rate limits, signed requests, obfuscated JS, a mobile protocol, messy data, and more.
- Every challenge holds **part** of each product. Goal: scrape as much of the catalog as possible, as correctly as possible, and **join the parts into one record per product**.
- Flow: build against **practice** data → press **Go Live** (fresh data + a clock) → run the scraper **unchanged** → upload. Only live-run data counts. Uploads are graded automatically against ground truth (coverage, field accuracy, joins).
- The exact upload format and challenge details are on the candidate page. Follow them exactly. I'll paste them into `docs/` once I have them.
- Deliverables: private GitHub repo + README (how to run, what I found, what I'm unsure of, tools/AI used, hours spent), final upload, a 15-min presentation with a live demo at 22:30 IST. Hand-in deadline: 22:00 IST.

## Scope rules (hard)
- Only my ScrapeMart host. No other hosts, no other candidates' instances.
- No denial of service. Respect rate limits.
- Never commit secrets: enrollment code, API keys, tokens. Keep them in `.env` (gitignored).

## Approach
- **API-first.** Before parsing HTML, find the JSON/protobuf API behind the page (DevTools Network, initiator stack). Parse HTML only if there's no API.
- **Plain HTTP by default** (httpx / curl_cffi). Replicate auth, cookies and signatures in Python. Use Playwright **only** as a fallback: to get cookies/tokens or to call the site's own JS signer, then hand off to httpx.
- **Fetch → save raw → parse → join → validate.** Save every successful response to disk before parsing, so a parser bug never means re-fetching.
- **Resumable:** skip IDs whose raw file already exists. Atomic writes (tmp + `os.replace`). Log failures to `failed.jsonl`.
- **Never save signatures or short-lived tokens.** Sign at the moment a request is sent. On a 401/403 or restart, get a fresh session.
- **Keep practice and live data separate:** `raw/practice/...` vs `raw/live/<run_id>/...`. Nothing hardcoded from practice data (IDs, counts, tokens).
- **Watch for accuracy traps:** soft blocks (200 with fake or empty data), honeypot/hidden items, CSS/font tricks, different formats and IDs across challenges, pagination drift, duplicates, unicode/whitespace. Cross-check fields across challenges, and spot-check against what the browser visibly shows.

## Planned structure (helpers NOT built yet — build only when needed, keep it minimal)
```
common/http.py      # shared client: rate limiter, retry/backoff on 429/5xx/timeouts, honor Retry-After, log status
common/store.py     # raw save (atomic), done(id), failed.jsonl
challenges/<name>.py  # discover() -> ids, fetch(id) -> raw, parse(raw) -> partial record
run.py              # python run.py <challenge> --mode practice|live [--limit N]
join.py             # merge partial records by normalized product ID -> one record per product
validate.py         # check against the upload schema + sanity checks (no dup IDs, plausible values, orphan count)
NOTES.md            # timestamped log of approaches tried (becomes the presentation)
```

## Environment (Python 3.12 venv at `.venv`)
- Python: httpx[http2], curl_cffi, requests, playwright (+chromium), selectolax, parsel, orjson, aiolimiter, tenacity, polars, pandas, duckdb, pydantic, protobuf, grpcio-tools, bbpb (`import blackboxprotobuf`), python-dotenv, rich
- CLI (pipx): mitmproxy, frida-tools, objection
- System: node (`npx webcrack`), jq, protoc, jadx, apktool
- Ask before installing anything new.

## Don'ts
- **Don't hit endpoints repeatedly while testing.** Fetch a sample once, save it, then build and debug parsers against the saved files. Default `--limit` to something small (e.g. 5) during development. Ask before any full run.
- **No production-style code.** No frameworks, queues, DB servers, class hierarchies or heavy abstraction. Short, flat, readable scripts I can explain line by line.
- Don't brute-force or retry blindly: 401/403 → refresh the session; 404 → log and skip.
- Don't use parallel sessions or IP tricks to get around rate limits unless the instructions clearly allow it.
- Don't guess the upload format. Ask me or check `docs/`.
- Don't change working challenge code after going live, except to fix a bug I've approved.