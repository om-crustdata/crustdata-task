"""Quick C06 Wholesale test. Don't run while another challenge's scraper is running.

API: GET /wholesale/api/products[?cursor=] -> 20 products/page + next_cursor (valid 30 min).
Limits: ~2 req/s per IP (bursts of 4); a per-RUN request allowance: 620 for a whole live run,
3,100/hour in practice. Refused requests (429, 503) count too. X-Quota-Total-Remaining shows what's left.
So in live every wasted request matters: pace well under the limit and keep retries rare.

python tests/c06/test-c06.py probe        # read the page + its JS, try page-size params (~12 requests)
python tests/c06/test-c06.py walk [N]     # follow the cursor for N pages (default 5)
"""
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
s = httpx.Client(base_url=os.environ["SCRAPEMART_URL"], http2=True, timeout=20)
API = "/wholesale/api/products"


def get(path, **kw):
    time.sleep(0.7)  # under 2 req/s, never bursting
    r = s.get(path, **kw)
    quota = r.headers.get("x-quota-total-remaining")
    print(f"  {r.status_code} {path} {kw.get('params') or ''} quota_left={quota} "
          f"retry_after={r.headers.get('retry-after')} rl={r.headers.get('ratelimit-policy')}")
    return r


def probe():
    page = get("/wholesale/")
    (OUT / "page.html").write_text(page.text)
    for src in re.findall(r'<script src="([^"]+)"', page.text):
        js = get(src).text
        (OUT / Path(src).name).write_text(js)
        print(f"  script {src}: params/fields used ->",
              sorted(set(re.findall(r"[?&]([a-z_]+)=", js)) | set(re.findall(r"(?:limit|per_page|page_size|size|count)\b", js))))

    first = get(API).json()
    (OUT / "first.json").write_text(json.dumps(first))
    print("  keys:", list(first), "| items:", len(first.get("products") or first.get("items") or []))
    print("  first product:", json.dumps((first.get("products") or first.get("items") or [None])[0])[:600])
    for q in ("limit", "per_page", "page_size", "size", "count", "take"):
        b = get(API, params={q: "100"}).json()
        print(f"   {q}=100 -> {len(b.get('products') or b.get('items') or [])} products")
    cursor = first.get("next_cursor")
    if cursor:
        b = get(API, params={"cursor": cursor, "limit": "100"}).json()
        print(f"   cursor+limit=100 -> {len(b.get('products') or b.get('items') or [])} products")


def walk(pages):
    cursor, n, ids = None, 0, []
    while n < pages:
        r = get(API, params={"cursor": cursor} if cursor else None)
        if r.status_code != 200:
            print("  error:", r.text[:200])
            break
        b = r.json()
        (OUT / f"{n}.json").write_text(r.text)
        items = b.get("products") or b.get("items") or []
        ids += [str(p["id"]) for p in items]
        n += 1
        cursor = b.get("next_cursor")
        if not cursor:
            print("  last page")
            break
    print(f"{n} pages, {len(ids)} products, {len(set(ids))} unique")


if __name__ == "__main__":
    probe() if (sys.argv[1:] or ["probe"])[0] == "probe" else walk(int(sys.argv[2]) if len(sys.argv) > 2 else 5)
