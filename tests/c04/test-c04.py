"""Quick C04 Local stores test, following /stores/shop.js.

Per area: GET /stores/ (sid) -> GET /stores/areas/<area>/select (store_ctx cookie, 303 to /stores/shop)
-> GET /stores/shop (csrf meta) -> POST /stores/api/bootstrap with X-CSRF-Token (access_grant cookie)
-> GET /stores/api/products[?cursor=] -> {items, next_cursor}. On 401 grant_expired: bootstrap again, retry once.

python tests/c04/test-c04.py [pages per area]   # default 3; 0 = until next_cursor is empty
"""
import base64
import json
import os
import re
import sys
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
OUT = Path(__file__).parent / "out"
OUT.mkdir(exist_ok=True)
pages = int(sys.argv[1]) if len(sys.argv) > 1 else 3

s = httpx.Client(base_url=os.environ["SCRAPEMART_URL"], http2=True, timeout=20, follow_redirects=True)


def get(path, **kw):
    time.sleep(1.0)  # 60 req/min
    return s.request(kw.pop("method", "GET"), path, **kw)


def token(name):
    t = s.cookies.get(name, "")
    p = t.split(".")[0]
    return json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4))) if p else None


def bootstrap(csrf):
    r = get("/stores/api/bootstrap", method="POST", headers={"X-CSRF-Token": csrf})
    print(f"   bootstrap {r.status_code} grant={token('access_grant')}")
    r.raise_for_status()


r = get("/stores/")
areas = re.findall(r'href="/stores/areas/([^/"]+)/select"', r.text)
print("areas:", areas)
items, stats = [], {}

for area in areas:
    r = get(f"/stores/areas/{area}/select")  # follows the 303 to /stores/shop
    csrf = re.search(r'<meta name="csrf-token" content="([^"]+)"', r.text).group(1)
    print(f"\n== {area}: landed on {r.url.path}, store_ctx={token('store_ctx')}")
    bootstrap(csrf)
    cursor, n, grants = None, 0, 1
    while True:
        r = get("/stores/api/products", params={"cursor": cursor} if cursor else None)
        body = r.json()
        if r.status_code == 401 and body.get("error", {}).get("code") == "grant_expired":
            print(f"   page {n}: grant_expired -> bootstrap")
            bootstrap(csrf)
            grants += 1
            continue
        if r.status_code != 200:
            print(f"   page {n}: {r.status_code} {body}")
            break
        (OUT / f"{area}-{n}.json").write_text(r.text)
        if n == 0:
            print("   keys:", list(body), "| item:", body["items"][0] if body["items"] else None)
        for it in body["items"]:
            it["_area"] = area
        items += body["items"]
        n += 1
        cursor = body.get("next_cursor")
        if not cursor or (pages and n >= pages):
            break
    stats[area] = {"pages": n, "items": sum(i["_area"] == area for i in items), "grants": grants, "ended": not cursor}

with open(OUT / "items.jsonl", "w") as f:
    for it in items:
        f.write(json.dumps(it, ensure_ascii=False) + "\n")
ids = [i["id"] for i in items]
print("\n", stats, f"\n{len(items)} rows, {len(set(ids))} unique ids")
