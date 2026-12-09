"""C02 Deals: /deals/api/items, a cursor chain of 20 obfuscated rows per page (protocol v2, see /deals/app.js).

python c02.py fetch [--limit 5]   # raw pages -> raw/<mode>/c02/<page>.json
python c02.py parse               # raw pages -> raw/<mode>/c02/c02.jsonl (upload format)
Add --mode live for a live run. --limit 0 = follow the chain to the end.

Cursors are signed and expire after ~10 min, so a chain can't be resumed later:
fetch always walks from the first page, and restarts from it if a cursor is rejected.
"""
import argparse
import base64
import json
import os

from dotenv import load_dotenv

from common.http import Client, FetchError
from common.parse import clean_text
from common.store import Store

load_dotenv()
CHALLENGE = "c02"
API = "/deals/api/items"


def b64(s):
    """base64, standard or url-safe, padding optional -> bytes"""
    s = s.replace("-", "+").replace("_", "/")
    return base64.b64decode(s + "=" * (-len(s) % 4))


def b64url(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def is_page(response):
    return "data" in response.text  # a 200 without rows is a soft block


def next_params(body):
    """What app.js sends for the next page, or None on the last page."""
    if not body.get("next"):
        return None
    return {"cursor": b64url(bytes.fromhex(body["next"])),  # hex -> bytes -> base64url
            "nonce": b64url(b64(body["nonce"]))}             # base64 -> bytes -> base64url


def walk(store, client, limit):
    """Follow the chain from the first page. Returns pages saved."""
    params, n = None, 0
    while True:
        r = client.get(API, params=params, check=is_page)
        body = r.json()
        assert body.get("v") == 2, f"protocol changed: v={body.get('v')}"  # client logic may differ
        n += 1
        store.save(n, r)
        if n % 50 == 0:
            print(f"  page {n}")
        params = next_params(body)
        if params is None or (limit and n >= limit):
            return n


def fetch(store, client, limit):
    for attempt in range(3):
        try:
            n = walk(store, client, limit)
            print(f"saved {n} pages; chain {'ended' if n != limit else 'stopped at --limit'}")
            return
        except FetchError as e:  # expired/rejected cursor: the chain must start over
            store.fail(f"attempt-{attempt}", e)
            print(f"chain broke ({e}); restarting from page 1")
    print("gave up after 3 attempts; see failed.jsonl")


def decode_item(it):
    """Mirror of decodeItem() in /deals/app.js, mapped to upload field names."""
    return {
        "id": str(int(it["i"], 16)),                         # hex u64 -> decimal string
        "title": clean_text(b64(it["n"]).decode("utf-8")),
        "currency": bytes.fromhex(it["c"]).decode(),         # '555344' -> 'USD'
        "price_minor": int(it["p"], 16),                     # hex u32
        "deal_price_minor": int(b64(it["d"]).decode(), 16),  # base64 of a hex u32
        "promo_text": clean_text(b64(it["t"]).decode("utf-8"), collapse=False),
    }


def parse(store):
    products, rows, dupes, conflicts = {}, 0, 0, []
    for rec in store.all():
        for it in json.loads(b64(json.loads(rec["body"])["data"])):
            rows += 1
            p = decode_item(it)
            old = products.setdefault(p["id"], p)
            if old is not p:
                dupes += 1
                if old != p:
                    conflicts.append((rec["key"], old, p))
    n, path = store.write_output(products.values())
    print(f"{rows} rows, {n} unique products, {dupes} repeats -> {path}")
    if conflicts:
        print(f"WARNING {len(conflicts)} ids with differing values (kept first seen), e.g. {conflicts[:2]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["fetch", "parse"])
    ap.add_argument("--mode", default="practice", choices=["practice", "live"])
    ap.add_argument("--limit", type=int, default=5, help="pages to fetch; 0 = whole chain")
    a = ap.parse_args()
    store = Store(CHALLENGE, a.mode)
    if a.step == "fetch":
        fetch(store, Client(os.environ["SCRAPEMART_URL"], rate=1.0), a.limit)
    else:
        parse(store)
