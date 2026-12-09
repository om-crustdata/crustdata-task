"""Quick C05 Members test: sign in, then page /members/catalog?page=N (HTML, 100 items/page).

Members data is limited per ACCOUNT: 6 req/min, across all sessions. So 10 s between catalog requests.
Needs MEMBER_EMAIL and MEMBER_PASSWORD in .env.

python tests/c05/test-05.py [pages]   # default 1; saves tests/c05/out/page-<n>.html
"""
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
pages = int(sys.argv[1]) if len(sys.argv) > 1 else 1

s = httpx.Client(base_url=os.environ["SCRAPEMART_URL"], http2=True, timeout=20, follow_redirects=True)


def sign_in():
    r = s.get("/members/signin")
    csrf = re.search(r'name="csrf" value="([^"]+)"', r.text).group(1)
    r = s.post("/members/signin", data={"csrf": csrf, "email": os.environ["MEMBER_EMAIL"],
                                        "password": os.environ["MEMBER_PASSWORD"]})
    print("sign in:", r.status_code, r.url.path, "| signed in:", "signin" not in r.url.path)


sign_in()
for n in range(1, pages + 1):
    time.sleep(10)  # 6 req/min per account
    r = s.get("/members/catalog", params={"page": n})
    print(n, r.status_code, r.url.path, {k: v for k, v in r.headers.items() if k.startswith("ratelimit") or k == "retry-after"})
    (OUT / f"page-{n}.html").write_text(r.text)
    if "signin" in r.url.path:
        print("   bounced to sign in (session ended)")
        break
    print("   cards:", len(re.findall(r'class="card product', r.text)), "| li:", len(re.findall(r"<li", r.text)))
