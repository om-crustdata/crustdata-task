"""Quick C03 Developer API test, the way the site's own explorer (/developers/app.js 2.4.1) works.

The docs describe v1 (+ API key), but v1 answers `deprecation: true` in a capped preview mode: retired.
The explorer uses v2: GET /developers/api/v2/catalog?after=<cursor>, header X-Client: web/2.4.1,
and a session cookie set by opening /developers/explorer/. Rate limit 30/min.

python tests/c03/test-c03.py [pages]     # default 3; 0 = until no continuation
"""
import json
import os
import sys
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
BASE = os.environ["SCRAPEMART_URL"]
OUT = Path(__file__).parent / "out"
OUT.mkdir(exist_ok=True)

s = httpx.Client(base_url=BASE, http2=True, timeout=20, follow_redirects=True)


def open_explorer():
    r = s.get("/developers/explorer/")
    print("explorer", r.status_code, "cookies:", list(s.cookies.keys()))


pages = int(sys.argv[1]) if len(sys.argv) > 1 else 3
open_explorer()
after, n, items, errors = None, 0, [], []

while True:
    time.sleep(2.0)  # 30 req/min
    r = s.get("/developers/api/v2/catalog", params={"after": after} if after else None,
              headers={"X-Client": "web/2.4.1", "referer": BASE + "/developers/explorer/"})
    print(n, r.status_code, r.headers.get("ratelimit-remaining"))
    if r.status_code != 200:
        errors.append((n, r.status_code, r.text[:200]))
        print("   error:", r.text[:200])
        if r.status_code == 401:
            open_explorer()  # session expired: start a new one and retry the same cursor
            continue
        if r.status_code == 429:
            time.sleep(int(r.headers.get("retry-after", "5")))
            continue
        break
    body = r.json()
    (OUT / f"{n}.json").write_text(r.text)
    if n == 0:
        print("   top-level keys:", list(body), "| item keys:", list(body["items"][0]) if body["items"] else None)
    items += body["items"]
    print(f"   {len(body['items'])} items, continuation: {body.get('continuation')}")
    n += 1
    after = (body.get("continuation") or {}).get("after")
    if not after or (pages and n >= pages):
        break

with open(OUT / "items.jsonl", "w") as f:
    for it in items:
        f.write(json.dumps(it, ensure_ascii=False) + "\n")
print(f"{n} pages, {len(items)} items, {len({i['id'] for i in items})} unique, errors: {errors}")
