"""C06 Wholesale: /wholesale/api/products[?cursor=], 20 products/page (fixed), next_cursor valid 30 min.

The constraint is a per-RUN request allowance (620 for a whole live run; 3,100/hour in practice), and refused
requests (429, 503) count too. So: pace under the ~2 req/s limit so we never get a 429, wait the full
Retry-After on a 503 (about 6% of requests in practice), never re-fetch a saved page, and stop cleanly
on quota_exhausted. X-Quota-Total-Remaining is printed as we go.

python c06.py fetch [--limit 5]   # raw pages -> raw/<mode>/c06/<n>.json
python c06.py parse               # -> raw/<mode>/c06/c06.jsonl (upload format)
Add --mode live for a live run. --limit 0 = whole chain. A rerun resumes from the last saved cursor.
"""
import argparse
import base64
import json
import os
import time

import httpx
from dotenv import load_dotenv

from common.parse import clean_text
from common.store import Store

load_dotenv()
CHALLENGE = "c06"
API = "/wholesale/api/products"


def cursor_alive(cursor):
    payload = cursor.split(".")[0]
    e = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))["e"]
    return e / 1000 > time.time() + 60


def resume_point(store):
    """(next page number, cursor); (None, None) if the chain is complete."""
    saved = sorted(int(p.stem) for p in store.dir.glob("*.json") if p.stem.isdigit())
    if not saved:
        return 0, None
    cursor = json.loads(json.loads(store.path(saved[-1]).read_bytes())["body"]).get("next_cursor")
    if not cursor:
        return None, None
    if not cursor_alive(cursor):
        raise SystemExit("last saved cursor expired: delete raw/<mode>/c06/ to start over (costs quota)")
    return saved[-1] + 1, cursor


def fetch(store, limit):
    session = httpx.Client(base_url=os.environ["SCRAPEMART_URL"], http2=True, timeout=30)
    n, cursor = resume_point(store)
    if n is None:
        print("chain already complete")
        return
    print(f"starting at page {n}" + (" (resumed)" if cursor else ""))
    requests_made, refused, quota = 0, 0, None
    while not (limit and n >= limit):
        time.sleep(0.6)  # ~1.7 req/s: under 2/s, never a burst, so no 429s to pay for
        try:
            r = session.get(API, params={"cursor": cursor} if cursor else None)
        except httpx.TransportError as e:  # nothing reached the API: retry after a pause
            print(f"  page {n}: {e!r}; retrying in 5s")
            time.sleep(5)
            continue
        requests_made += 1
        quota = r.headers.get("x-quota-total-remaining", quota)
        if r.status_code in (429, 503):
            refused += 1
            body = r.json() if "json" in r.headers.get("content-type", "") else {}
            code = body.get("error", {}).get("code")
            wait = int(r.headers.get("retry-after", "1")) if r.headers.get("retry-after", "").isdigit() else 2
            if code == "quota_exhausted":
                store.fail(n, f"quota_exhausted, retry-after {wait}s")
                print(f"QUOTA EXHAUSTED at page {n}; saved pages are kept. Retry-After {wait}s")
                break
            print(f"  page {n}: {r.status_code} {code}; waiting {wait}s (quota left {quota})")
            time.sleep(wait)
            continue
        if r.status_code != 200:
            store.fail(n, f"HTTP {r.status_code}: {r.text[:200]}")
            print(f"page {n}: HTTP {r.status_code}, stopping: {r.text[:200]}")
            break
        store.save(n, r)
        cursor = r.json().get("next_cursor")
        n += 1
        if n % 50 == 0:
            print(f"  page {n}, quota left {quota}")
        if not cursor:
            print(f"chain ended at page {n - 1}")
            break
    print(f"{requests_made} requests ({refused} refused), quota left {quota}")


def parse(store):
    products, rows, dupes, conflicts = {}, 0, 0, []
    for rec in store.all():
        for it in json.loads(rec["body"])["items"]:
            rows += 1
            p = {
                "id": str(it["id"]),
                "title": clean_text(it["title"]),
                "currency": it["currency"],
                "price_minor": it["price_minor"],
                "variants": [{"id": str(v["id"]), "sku": v["sku"], "color": v["color"], "size": v["size"],
                              "stock": v["stock"], "price_minor": v["price_minor"]} for v in it["variants"]],
            }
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
    ap.add_argument("--limit", type=int, default=5, help="pages; 0 = whole chain")
    a = ap.parse_args()
    store = Store(CHALLENGE, a.mode)
    fetch(store, a.limit) if a.step == "fetch" else parse(store)
