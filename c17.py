"""C17 app Catalog tab: GET /m/v1/products[?cursor=], JSON, every request HMAC-signed (from the decompiled app).

Session: POST /m/v1/session with the app bearer (APP_BEARER) -> {session, seed, expires_in: 900}.
Signing key = HKDF-SHA256(ikm=seed, salt=assignment_id, info="sm-mobile/2", 32 bytes): new key with every session.
X-SM-Signature = base64url-nopad(HMAC-SHA256(key, "SM1\\nGET\\n/m/v1/products\\n<sorted k=v query, RFC 3986 escaped>
                 \\n<sha256 hex of body (empty)>")). The query (cursor) is signed, so sign each request as it is sent.
Bad signature -> 401 bad_signature; session expiry -> 401: new session (new key) and retry the same cursor.
10 items/page (fixed). The app shows every served field: title, brand, category, seller, price, app price,
rating + review count, loyalty points.

python c17.py fetch [--limit 5]   # pages -> raw/<mode>/c17/<n>.json
python c17.py parse               # -> raw/<mode>/c17/c17.jsonl
Add --mode live for a live run. --limit 0 = whole chain. A rerun resumes from the last saved cursor.
"""
import argparse
import base64
import hashlib
import hmac
import json
import os
import time
import urllib.parse

import httpx
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from dotenv import load_dotenv

from common.parse import clean_text, rating_tenths
from common.store import Store

load_dotenv()
CHALLENGE = "c17"
API = "/m/v1/products"
UA = {"user-agent": "okhttp/5.5.1"}
ASSIGNMENT = json.load(open("enrollment.json"))["assignment_id"]


def sign_in(client):
    r = client.post("/m/v1/session", headers={**UA, "authorization": "Bearer " + os.environ["APP_BEARER"]},
                    json={"device": {"model": "sdk_gphone64_arm64", "os": "android"}})
    r.raise_for_status()
    j = r.json()
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=ASSIGNMENT.encode(),
               info=b"sm-mobile/2").derive(base64.b64decode(j["seed"]))
    return {"session": j["session"], "key": key, "renew_at": time.monotonic() + j["expires_in"] - 60}


def signature(key, method, path, params, body=b""):
    esc = lambda s: urllib.parse.quote(s, safe="-._~")  # RFC 3986 unreserved, uppercase hex: as the app
    query = "&".join(sorted(f"{esc(k)}={esc(v)}" for k, v in params))
    msg = "\n".join(["SM1", method, path, query, hashlib.sha256(body).hexdigest()])
    return base64.urlsafe_b64encode(hmac.new(key, msg.encode(), "sha256").digest()).rstrip(b"=").decode()


def resume_point(store):
    saved = sorted(int(p.stem) for p in store.dir.glob("*.json") if p.stem.isdigit())
    if not saved:
        return 0, None
    cursor = json.loads(json.loads(store.path(saved[-1]).read_bytes())["body"]).get("next")
    return (saved[-1] + 1, cursor) if cursor else (None, None)


def fetch(store, limit):
    client = httpx.Client(base_url=os.environ["SCRAPEMART_URL"], timeout=30)
    n, cursor = resume_point(store)
    if n is None:
        print("chain already complete")
        return
    print(f"starting at page {n}" + (" (resumed)" if cursor else ""))
    s = sign_in(client)
    while not (limit and n >= limit):
        time.sleep(0.6)  # 120 req/min allowed -> stay just under
        if time.monotonic() > s["renew_at"]:
            s = sign_in(client)
        params = [("cursor", cursor)] if cursor else []
        headers = {**UA, "x-sm-session": s["session"], "x-sm-signature": signature(s["key"], "GET", API, params)}
        try:
            r = client.get(API, params=params, headers=headers)
        except httpx.TransportError as e:
            print(f"  page {n}: {e!r}; retrying in 5s")
            time.sleep(5)
            continue
        if r.status_code in (401, 403):
            print(f"  page {n}: {r.status_code} {r.text[:80]}; new session")
            s = sign_in(client)
            continue
        if r.status_code in (429, 500, 502, 503, 504):
            wait = r.headers.get("retry-after", "")
            wait = int(wait) if wait.isdigit() else 5
            print(f"  page {n}: {r.status_code}; waiting {wait}s")
            time.sleep(wait)
            continue
        if r.status_code != 200 or "items" not in r.text:
            store.fail(n, f"HTTP {r.status_code}: {r.text[:200]}")
            print(f"page {n}: HTTP {r.status_code}, stopping: {r.text[:200]}")
            break
        store.save(n, r)
        cursor = r.json().get("next")
        n += 1
        if n % 50 == 0:
            print(f"  page {n} ({n * 10} products), run {r.headers.get('x-run-id')}")
        if not cursor:
            print(f"chain ended at page {n - 1}")
            break


def parse(store):
    products, rows, dupes, conflicts = {}, 0, 0, []
    for rec in store.all():
        # parse_float=str keeps the rating's exact decimal text (1.3 -> "1.3"), never a binary float
        for it in json.loads(rec["body"], parse_float=str)["items"]:
            rows += 1
            brand = clean_text(it["brand"]) if it.get("brand") is not None else ""
            p = {
                "id": str(it["id"]),
                "title": clean_text(it["title"]),
                "brand": None if brand in ("", "Unbranded") else brand,
                "category": it["category"],
                "seller_id": it["seller_id"],
                "currency": it["currency"],
                "price_minor": it["price_minor"],
                "app_price_minor": it["app_price_minor"],
                "rating": None if it["rating"] is None else rating_tenths(str(it["rating"])),
                "review_count": it["review_count"],
                "loyalty_points": it["loyalty_points"],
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
