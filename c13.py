"""C13 app Price history tab: POST /m/v1/prices, end-to-end encrypted (reimplemented from the decompiled app).

1. Session: POST /m/v1/session with the app bearer (APP_BEARER) -> session (15 min) in X-SM-Session.
2. Manifest: GET /m/v1/prices/manifest -> {manifest: b64 JSON, sig}. Verify sig (RSA-PSS SHA-256, salt 32) with the
   pinned rsa_manifest_key from enrollment.json (the app refuses an unverified manifest). Gives kid, mn, run, spki
   (server RSA key), exp (10 min).
3. Request: random AES-256 key + 12-byte IV. Body JSON {kid, mn, ek, iv, ct}:
   ek = RSA-OAEP(SHA-256, MGF1-SHA-256, label "sm-rsa/1") of the AES key with spki,
   ct = AES-GCM of {"cursor", "nonce", "ts"} with AAD "sm-rsa/1|<assignment>|<run>|POST /m/v1/prices|<kid>|<mn>".
4. Response {iv, ct}: AES-GCM with the same key, AAD + "|response" -> {items, next}. 10 items/page (fixed).
Errors stale_key / manifest_expired -> new manifest; session_expired / 401 -> new session + manifest (as the app does).
Saved raw = the decrypted response JSON (the ciphertext is useless once the one-time key is gone).

python c13.py fetch [--limit 5]   # pages -> raw/<mode>/c13/<n>.json
python c13.py parse               # -> raw/<mode>/c13/c13.jsonl
Add --mode live for a live run. --limit 0 = whole chain. A rerun resumes from the last saved cursor.
"""
import argparse
import base64
import json
import os
import secrets
import time

import httpx
import orjson
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from dotenv import load_dotenv

from common.parse import clean_text
from common.store import Store, now, write_atomic

load_dotenv()
CHALLENGE = "c13"
UA = {"user-agent": "okhttp/5.5.1"}
ENROLL = json.load(open("enrollment.json"))
OAEP = padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=b"sm-rsa/1")


class Expired(Exception):
    """Session or manifest no longer accepted: get fresh ones and retry the same cursor."""


def b64(data):
    return base64.b64encode(data).decode()


def sign_in(client):
    r = client.post("/m/v1/session", headers={**UA, "authorization": "Bearer " + os.environ["APP_BEARER"]},
                    json={"device": {"model": "sdk_gphone64_arm64", "os": "android"}})
    r.raise_for_status()
    return r.json()["session"]


def get_manifest(client, session):
    r = client.get("/m/v1/prices/manifest", headers={**UA, "x-sm-session": session})
    if r.status_code == 401:
        raise Expired("session")
    r.raise_for_status()
    raw, sig = base64.b64decode(r.json()["manifest"]), base64.b64decode(r.json()["sig"])
    pinned = serialization.load_pem_public_key(ENROLL["rsa_manifest_key"].encode())
    pinned.verify(sig, raw, padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32), hashes.SHA256())
    man = json.loads(raw)
    assert man["assignment"] == ENROLL["assignment_id"], "manifest for another assignment"
    man["key"] = serialization.load_der_public_key(base64.b64decode(man["spki"]))
    man["aad"] = f"sm-rsa/1|{ENROLL['assignment_id']}|{man['run']}|POST /m/v1/prices|{man['kid']}|{man['mn']}".encode()
    return man


def prices_page(client, session, man, cursor):
    """One encrypted request -> decrypted {items, next}."""
    key, iv = secrets.token_bytes(32), secrets.token_bytes(12)
    nonce = base64.urlsafe_b64encode(secrets.token_bytes(16)).rstrip(b"=").decode()
    plain = json.dumps({"cursor": cursor or "", "nonce": nonce, "ts": int(time.time() * 1000)}).encode()
    body = {"kid": man["kid"], "mn": man["mn"], "ek": b64(man["key"].encrypt(key, OAEP)), "iv": b64(iv),
            "ct": b64(AESGCM(key).encrypt(iv, plain, man["aad"]))}
    r = client.post("/m/v1/prices", headers={**UA, "x-sm-session": session, "content-type": "application/json"},
                    json=body)
    if r.status_code != 200:
        code = r.json().get("error", {}).get("code") if "json" in r.headers.get("content-type", "") else None
        if r.status_code == 401 or code in ("stale_key", "manifest_expired", "session_expired", "session_required"):
            raise Expired(code or r.status_code)
        if r.status_code in (429, 500, 502, 503, 504):
            wait = r.headers.get("retry-after", "")
            raise TimeoutError(int(wait) if wait.isdigit() else 5)
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
    j = r.json()
    plain = AESGCM(key).decrypt(base64.b64decode(j["iv"]), base64.b64decode(j["ct"]), man["aad"] + b"|response")
    return json.loads(plain), r.headers.get("x-run-id")


def resume_point(store):
    saved = sorted(int(p.stem) for p in store.dir.glob("*.json") if p.stem.isdigit())
    if not saved:
        return 0, None
    cursor = json.loads(store.path(saved[-1]).read_bytes())["body"].get("next")
    return (saved[-1] + 1, cursor) if cursor else (None, None)


def fetch(store, limit):
    client = httpx.Client(base_url=os.environ["SCRAPEMART_URL"], timeout=30)
    n, cursor = resume_point(store)
    if n is None:
        print("chain already complete")
        return
    print(f"starting at page {n}" + (" (resumed)" if cursor else ""))
    session, man = None, None
    while not (limit and n >= limit):
        time.sleep(0.6)  # 120 req/min allowed -> stay just under
        try:
            if session is None:
                session = sign_in(client)
            if man is None or man["exp"] / 1000 < time.time() + 30:  # renew the manifest before it expires
                man = get_manifest(client, session)
            data, run = prices_page(client, session, man, cursor)
        except Expired as e:
            print(f"  page {n}: {e} expired, new session + manifest")
            session, man = None, None
            continue
        except TimeoutError as e:
            print(f"  page {n}: busy, waiting {e.args[0]}s")
            time.sleep(e.args[0])
            continue
        except httpx.TransportError as e:
            print(f"  page {n}: {e!r}; retrying in 5s")
            time.sleep(5)
            continue
        except RuntimeError as e:
            store.fail(n, e)
            print(f"page {n}: {e}, stopping")
            break
        write_atomic(store.path(n), orjson.dumps({"key": str(n), "url": "/m/v1/prices", "run": run,
                                                 "fetched_at": now(), "body": data}))
        cursor = data.get("next")
        n += 1
        if n % 50 == 0:
            print(f"  page {n} ({n * 10} products), run {run}")
        if not cursor:
            print(f"chain ended at page {n - 1}")
            break


def parse(store):
    products, rows, dupes, conflicts = {}, 0, 0, []
    for rec in store.all():
        for it in rec["body"]["items"]:
            rows += 1
            brand = clean_text(it["brand"]) if it.get("brand") is not None else ""
            p = {
                "id": str(it["id"]),
                "title": clean_text(it["title"]),
                "brand": None if brand in ("", "Unbranded") else brand,
                "currency": it["currency"],
                "price_minor": it["price_minor"],
                "price_history": [{"days_ago": h["days_ago"], "price_minor": h["price_minor"]}
                                  for h in it["price_history"]],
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
