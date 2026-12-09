"""Quick C02 Deals protocol test: follow the cursor chain, decode rows like /deals/app.js does.

python tests/c02/test-c02.py [pages]     # default 3 pages; 0 = until no `next`
Saves each raw response to tests/c02/out/<n>.json and decoded rows to tests/c02/out/items.jsonl.
"""
import base64
import json
import os
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
BASE = os.environ["SCRAPEMART_URL"]
OUT = Path(__file__).parent / "out"
OUT.mkdir(exist_ok=True)


def b64(s):  # standard or url-safe, padding optional
    s = s.replace("-", "+").replace("_", "/")
    return base64.b64decode(s + "=" * (-len(s) % 4))


def b64url(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def decode_item(it):
    return {
        "id": str(int(it["i"], 16)),                      # hex u64 -> decimal string
        "title": b64(it["n"]).decode("utf-8"),
        "currency": bytes.fromhex(it["c"]).decode(),       # '555344' -> 'USD'
        "price_minor": int(it["p"], 16),                   # hex u32
        "deal_price_minor": int(b64(it["d"]).decode(), 16),  # base64 of hex u32
        "promo_text": b64(it["t"]).decode("utf-8"),
    }


pages = int(sys.argv[1]) if len(sys.argv) > 1 else 3
s = requests.Session()
s.headers["referer"] = BASE + "/deals/"
params, n, items = None, 0, []

while True:
    r = s.get(BASE + "/deals/api/items", params=params, timeout=20)
    print(n, r.status_code, r.headers.get("ratelimit-remaining"), r.url[:90])
    if r.status_code == 429:
        time.sleep(int(r.headers.get("retry-after", "5")))
        continue
    body = r.json()
    (OUT / f"{n}.json").write_text(r.text)
    if not r.ok:
        print("error:", body)
        break
    assert body.get("v") == 2, f"protocol changed: v={body.get('v')}"
    rows = [decode_item(it) for it in json.loads(b64(body["data"]))]
    items += rows
    print(f"   {len(rows)} rows, first: {rows[0] if rows else None}")
    n += 1
    if not body.get("next") or (pages and n >= pages):
        break
    params = {"cursor": b64url(bytes.fromhex(body["next"])), "nonce": b64url(b64(body["nonce"]))}
    time.sleep(1.0)  # 60 req/min

with open(OUT / "items.jsonl", "w") as f:
    for it in items:
        f.write(json.dumps(it, ensure_ascii=False) + "\n")
ids = [i["id"] for i in items]
print(f"{n} pages, {len(items)} rows, {len(set(ids))} unique ids, last page reached: {not body.get('next')}")
