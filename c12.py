"""C12 app Warehouse tab: POST /m/v1/warehouse, protobuf over HTTP (what the Android app sends).

Sign-in: POST /m/v1/session with the app's bearer token (APP_BEARER in .env) -> {session, seed, expires_in: 900}.
The session goes in X-SM-Session. Sessions last 15 min (and can be ended any time): on 401 sign in again and
retry the same cursor.

Request  (CatalogRequest):  1 protocol=3, 2 page_size (server max 25; the app sends 10), 3 cursor (absent on page 1)
Response (CatalogResponse): 1 protocol, 2 repeated Item, 3 next_cursor (empty at the end), 4 server_time_ms
Item: 1 id fixed64, 2 title, 3 brand, 4 currency enum, 5 price_minor int64, 7 status enum (raw number uploaded),
      9 repeated WarehouseStock {1 warehouse_id uint32, 2 on_hand int32, 3 delta SINT64 (zigzag)},
      10 stock_deltas packed SINT32 (zigzag). Types read from the app's protobuf-lite schema in classes.dex.
      Field 20 ("bin:G-24") is not in the app's schema: the app never shows it, so it is not uploaded.
Currency enum -> ISO code is not in the payload: derived in parse from products shared with other challenges (C01, C08) (must be unanimous).

python c12.py fetch [--limit 5]   # raw pages -> raw/<mode>/c12/<n>.json (protobuf kept as base64)
python c12.py parse               # -> raw/<mode>/c12/c12.jsonl
Add --mode live for a live run. --limit 0 = whole chain. A rerun resumes from the last saved cursor.
"""
import argparse
import base64
import json
import os
import time

import blackboxprotobuf
import httpx
from dotenv import load_dotenv

from common.parse import clean_text
from common.store import ROOT, Store

load_dotenv()
CHALLENGE = "c12"
API = "/m/v1/warehouse"
PAGE_SIZE = 25
UA = {"user-agent": "okhttp/5.5.1"}

# decode with the app's own field types (blackboxprotobuf would guess zigzag fields as plain ints)
TYPES = {
    "1": {"type": "int"},
    "2": {"type": "message", "message_typedef": {
        "1": {"type": "fixed64"}, "2": {"type": "string"}, "3": {"type": "string"}, "4": {"type": "int"},
        "5": {"type": "int"}, "7": {"type": "int"},
        "9": {"type": "message", "message_typedef": {"1": {"type": "uint"}, "2": {"type": "int"}, "3": {"type": "sint"}}},
        "10": {"type": "packed_sint"}, "20": {"type": "string"}}},
    "3": {"type": "string"},
    "4": {"type": "int"},
}


def as_list(x):
    return x if isinstance(x, list) else ([] if x is None else [x])


def varint(n):
    out = b""
    while True:
        b, n = n & 0x7F, n >> 7
        if not n:
            return out + bytes([b])
        out += bytes([b | 0x80])


def request_body(cursor):
    body = b"\x08\x03\x10" + varint(PAGE_SIZE)
    if cursor:
        c = cursor.encode()
        body += b"\x1a" + varint(len(c)) + c
    return body


def sign_in(client):
    r = client.post("/m/v1/session", headers={**UA, "authorization": "Bearer " + os.environ["APP_BEARER"]},
                    json={"device": {"model": "sdk_gphone64_arm64", "os": "android"}})
    r.raise_for_status()
    return r.json()["session"], time.monotonic() + r.json()["expires_in"] - 60  # renew a minute early


def decode(rec):
    msg, _ = blackboxprotobuf.decode_message(base64.b64decode(rec["body_b64"]), TYPES)
    return msg


def resume_point(store):
    saved = sorted(int(p.stem) for p in store.dir.glob("*.json") if p.stem.isdigit())
    if not saved:
        return 0, None
    cursor = decode(json.loads(store.path(saved[-1]).read_bytes())).get("3")
    return (saved[-1] + 1, cursor) if cursor else (None, None)


def fetch(store, limit):
    client = httpx.Client(base_url=os.environ["SCRAPEMART_URL"], timeout=30)
    n, cursor = resume_point(store)
    if n is None:
        print("chain already complete")
        return
    print(f"starting at page {n}" + (" (resumed)" if cursor else ""))
    session, renew_at = sign_in(client)
    while not (limit and n >= limit):
        time.sleep(0.6)  # 120 req/min allowed -> stay just under
        if time.monotonic() > renew_at:
            session, renew_at = sign_in(client)
        try:
            r = client.post(API, content=request_body(cursor),
                            headers={**UA, "x-sm-session": session, "content-type": "application/x-protobuf"})
        except httpx.TransportError as e:
            print(f"  page {n}: {e!r}; retrying in 5s")
            time.sleep(5)
            continue
        if r.status_code in (401, 403):
            print(f"  page {n}: {r.status_code}, signing in again")
            session, renew_at = sign_in(client)
            continue
        if r.status_code in (429, 500, 502, 503, 504):
            wait = r.headers.get("retry-after", "")
            wait = int(wait) if wait.isdigit() else 5
            print(f"  page {n}: {r.status_code}; waiting {wait}s")
            time.sleep(wait)
            continue
        if r.status_code != 200 or "protobuf" not in r.headers.get("content-type", ""):
            store.fail(n, f"HTTP {r.status_code}: {r.text[:200]}")
            print(f"page {n}: HTTP {r.status_code}, stopping: {r.text[:200]}")
            break
        store.save(n, r)
        msg, _ = blackboxprotobuf.decode_message(r.content, TYPES)
        cursor = msg.get("3")
        n += 1
        if n % 50 == 0:
            print(f"  page {n} ({n * PAGE_SIZE} products), run {r.headers.get('x-run-id')}")
        if not cursor:
            print(f"chain ended at page {n - 1}")
            break


def currency_map(store, products):
    """Enum number -> ISO code, from the same products in other challenges of this mode. Must be unanimous."""
    seen = {}
    for path in sorted((ROOT / store.dir.parent.name).glob("c*/c*.jsonl")):
        if path.parent.name == CHALLENGE or path.stem != path.parent.name:
            continue
        for line in open(path):
            p = json.loads(line)
            if p["id"] in products and "currency" in p:
                seen.setdefault(products[p["id"]]["_cur"], set()).add(p["currency"])
    for enum, codes in seen.items():
        assert len(codes) == 1, f"currency enum {enum} maps to several codes {codes}"
    return {enum: codes.pop() for enum, codes in seen.items()}


def parse(store):
    products, rows, dupes, conflicts, extra = {}, 0, 0, [], 0
    for rec in store.all():
        for it in as_list(decode(rec).get("2")):
            rows += 1
            extra += "20" in it
            brand = clean_text(it.get("3", ""))
            p = {
                "id": str(it["1"]),
                "title": clean_text(it.get("2", "")),
                "brand": None if brand in ("", "Unbranded") else brand,
                "_cur": it.get("4", 0),
                "price_minor": it.get("5", 0),
                "status": it.get("7", 0),
                "warehouses": [{"warehouse_id": w.get("1", 0), "on_hand": w.get("2", 0), "delta": w.get("3", 0)}
                               for w in as_list(it.get("9"))],
                "stock_deltas": as_list(it.get("10")),
            }
            old = products.setdefault(p["id"], p)
            if old is not p:
                dupes += 1
                if old != p:
                    conflicts.append((rec["key"], old, p))
    cmap = currency_map(store, products)
    unmapped = {p["_cur"] for p in products.values()} - set(cmap)
    print(f"currency enum map {cmap}; unmapped enums {unmapped or 'none'}")
    for p in products.values():
        cur = p.pop("_cur")
        if not unmapped:  # only upload currency when every enum value is known
            p["currency"] = cmap[cur]
    n, path = store.write_output(products.values())
    print(f"{rows} rows, {n} unique products, {dupes} repeats, {extra} items with field 20 (ignored) -> {path}")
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
