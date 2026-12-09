"""C03 Developer API: the current API is v2, the one the site's explorer (/developers/app.js 2.4.1) uses.
(The documented v1 is retired: deprecation header, preview capped at 40 products. Earns nothing.)

GET /developers/api/v2/catalog[?after=<cursor>], header X-Client: web/2.4.1, cookie from /developers/explorer/.
50 items/page (page size can't be changed), 30 req/min, signed cursor valid ~30 min.

python c03.py fetch [--limit 5]   # raw pages -> raw/<mode>/c03/<page>.json
python c03.py parse               # raw pages -> raw/<mode>/c03/c03.jsonl (upload format)
Add --mode live for a live run. --limit 0 = follow the chain to the end.
A rerun resumes from the last saved page if its cursor hasn't expired, else starts over.
"""
import argparse
import base64
import json
import os
import time

from dotenv import load_dotenv

from common.http import Client, FetchError
from common.parse import clean_text
from common.store import Store

load_dotenv()
CHALLENGE = "c03"
API = "/developers/api/v2/catalog"
HEADERS = {"X-Client": "web/2.4.1"}


def open_explorer(session):
    """Opening the explorer page sets the api_session cookie. Called at start and on any 401."""
    session.get("/developers/explorer/")


def is_page(response):
    return '"items"' in response.text  # a 200 without items is a soft block


def cursor_alive(after):
    """The cursor is '<base64 json>.<signature>' with e = expiry in ms. Keep a minute of margin."""
    payload = after.split(".")[0]
    e = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))["e"]
    return e / 1000 > time.time() + 60


def resume_point(store):
    """(next page number, cursor) to continue from the last saved page, or (1, None) to start over."""
    saved = sorted(int(p.stem) for p in store.dir.glob("*.json") if p.stem.isdigit())
    if not saved:
        return 1, None
    body = json.loads(json.loads(store.path(saved[-1]).read_bytes())["body"])
    after = (body.get("continuation") or {}).get("after")
    if after is None:
        return None, None  # chain already complete
    if cursor_alive(after):
        return saved[-1] + 1, after
    return 1, None


def walk(store, client, limit):
    n, after = resume_point(store)
    if n is None:
        print("chain already complete")
        return
    print(f"starting at page {n}" + (" (resumed)" if after else ""))
    while not (limit and n > limit):
        r = client.get(API, params={"after": after} if after else None, headers=HEADERS, check=is_page)
        body = r.json()
        assert body.get("protocol") == 2, f"protocol changed: {body.get('protocol')}"
        store.save(n, r)
        if n % 50 == 0:
            print(f"  page {n}")
        after = (body.get("continuation") or {}).get("after")
        if not after:
            print(f"chain ended at page {n}")
            return
        n += 1
    print(f"stopped at --limit {limit}")


def fetch(store, client, limit):
    open_explorer(client.session)
    for attempt in range(3):
        try:
            walk(store, client, limit)
            return
        except FetchError as e:  # rejected/expired cursor: resume_point() decides where to restart
            store.fail(f"attempt-{attempt}", e)
            print(f"chain broke ({e}); retrying")
            open_explorer(client.session)
    print("gave up after 3 attempts; see failed.jsonl")


def parse(store):
    products, rows, dupes, conflicts = {}, 0, 0, []
    for rec in store.all():
        for it in json.loads(rec["body"])["items"]:
            rows += 1
            p = {
                "id": str(it["id"]),
                "sku": clean_text(it["sku"], collapse=False),
                "title": clean_text(it["title"]),
                "category": it["category"],
                "currency": it["currency"],
                "price_minor": it["price_minor"],
                "tags": [clean_text(t, collapse=False) for t in it["tags"]],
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
    ap.add_argument("--limit", type=int, default=5, help="pages to fetch; 0 = whole chain")
    a = ap.parse_args()
    store = Store(CHALLENGE, a.mode)
    if a.step == "fetch":
        fetch(store, Client(os.environ["SCRAPEMART_URL"], rate=0.5, refresh=open_explorer), a.limit)
    else:
        parse(store)
