"""C13 price history: one manifest + one encrypted /m/v1/prices request, response decrypted. Writes tests/c13/out/."""
import base64
import json
import os
import secrets
import time
from pathlib import Path

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from dotenv import load_dotenv

load_dotenv(".env")
B = os.environ["SCRAPEMART_URL"]
E = json.load(open("enrollment.json"))
UA = {"user-agent": "okhttp/5.5.1"}
OUT = Path("tests/c13/out")
OUT.mkdir(parents=True, exist_ok=True)
c = httpx.Client(base_url=B, timeout=30)

s = c.post("/m/v1/session", headers={**UA, "authorization": "Bearer " + os.environ["APP_BEARER"]},
           json={"device": {"model": "sdk_gphone64_arm64", "os": "android"}}).json()["session"]
H = {**UA, "x-sm-session": s}

# 1. manifest, verified against the pinned key from enrollment
m = c.get("/m/v1/prices/manifest", headers=H).json()
raw, sig = base64.b64decode(m["manifest"]), base64.b64decode(m["sig"])
pinned = serialization.load_pem_public_key(E["rsa_manifest_key"].encode())
pinned.verify(sig, raw, padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32), hashes.SHA256())
man = json.loads(raw)
print("manifest verified:", {k: v for k, v in man.items() if k not in ("spki", "mn")})
server_key = serialization.load_der_public_key(base64.b64decode(man["spki"]))

# 2. encrypted request
aad = f"sm-rsa/1|{E['assignment_id']}|{man['run']}|POST /m/v1/prices|{man['kid']}|{man['mn']}".encode()
key, iv = secrets.token_bytes(32), secrets.token_bytes(12)
plain = json.dumps({"cursor": "", "nonce": base64.urlsafe_b64encode(secrets.token_bytes(16)).rstrip(b"=").decode(),
                    "ts": int(time.time() * 1000)}).encode()
ek = server_key.encrypt(key, padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=b"sm-rsa/1"))
body = {"kid": man["kid"], "mn": man["mn"], "ek": base64.b64encode(ek).decode(), "iv": base64.b64encode(iv).decode(),
        "ct": base64.b64encode(AESGCM(key).encrypt(iv, plain, aad)).decode()}
r = c.post("/m/v1/prices", headers={**H, "content-type": "application/json"}, json=body)
print("prices:", r.status_code, {k: v for k, v in r.headers.items() if k.startswith(("ratelimit", "retry", "x-run"))})
if r.status_code != 200:
    raise SystemExit(r.text[:300])

# 3. decrypt response
j = r.json()
data = json.loads(AESGCM(key).decrypt(base64.b64decode(j["iv"]), base64.b64decode(j["ct"]), aad + b"|response"))
(OUT / "prices-p1.json").write_text(json.dumps(data, ensure_ascii=False, indent=1))
print("keys:", list(data), "| items:", len(data["items"]), "| next:", (data.get("next") or "")[:60])
print(json.dumps(data["items"][0], ensure_ascii=False)[:400])
