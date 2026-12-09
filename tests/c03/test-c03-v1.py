"""Test the documented v1 API (/developers/api/v1/products) the way the docs page describes it.

python tests/c03/test-c03-v1.py [pages]   # default 5
"""
import os
import sys
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
s = httpx.Client(base_url=os.environ["SCRAPEMART_URL"], http2=True, timeout=20)
H = {"X-Client": "partner/1.0"}
pages = int(sys.argv[1]) if len(sys.argv) > 1 else 5

for page in range(1, pages + 1):
    r = s.get("/developers/api/v1/products", params={"page": page, "per_page": 100}, headers=H)
    b = r.json()
    extra = {k: v for k, v in r.headers.items() if k in ("deprecation", "sunset", "link", "warning", "ratelimit-policy")}
    meta = {k: v for k, v in b.items() if k != "products"}
    print(page, r.status_code, len(b.get("products", [])), "products |", meta, "|", extra)
    if not b.get("products"):
        break
    time.sleep(1.0)

# does an API key change anything? (we have none from a dashboard, so a made-up one)
r = s.get("/developers/api/v1/products", params={"page": 1, "per_page": 100}, headers={**H, "X-Api-Key": "test"})
print("with X-Api-Key=test:", r.status_code, r.text[:200])
