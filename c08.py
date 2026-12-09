"""C08 Affiliate feed: GET /feed/api/products?page=N, 100 products/page, pages 1..1000, no sign-in.
Scored by SPEED: time from the first product served to every product served once (60 pts <15 min, 40 <30, 20 in run).

Limits are per exit IP and depend on the IP: most pool exits allow 6/min, some only 1/min, direct (our IP) 2/min.
The pool (enrollment.json "proxy", the only place a proxy is allowed) has ~10 distinct exit IPs shared by all tiers,
and the counter is per IP whatever the tier, so the tier name adds nothing. Sticky sessions pin an exit.

Plan: find one sticky session per distinct exit IP, then run one worker thread per exit (plus direct), each paced at
exactly its own RateLimit-Policy. 429 -> page goes back on the queue, wait Retry-After. Dead exits (502) are retired.

python c08.py fetch [--limit 5]   # pages -> raw/<mode>/c08/<page>.json (resumable)
python c08.py parse               # -> raw/<mode>/c08/c08.jsonl
Add --mode live for a live run. --limit 0 = all 1,000 pages.
"""
import argparse
import json
import os
import queue
import re
import threading
import time

import httpx
from dotenv import load_dotenv

from common.parse import clean_text, price_to_minor
from common.store import Store

load_dotenv()
CHALLENGE = "c08"
API = "/feed/api/products"
lock = threading.Lock()  # for print and shared counters


def proxy_url(session):
    p = json.load(open("enrollment.json"))["proxy"]
    host = p["url"].split("://", 1)[1]
    return f"http://{p['username']}-tier-datacenter-session-{session}:{p['password']}@{host}"


def per_minute(response):
    """'6;w=60' -> 6 requests per 60 s -> seconds between requests."""
    m = re.match(r"(\d+);w=(\d+)", response.headers.get("ratelimit-policy", ""))
    return int(m.group(2)) / int(m.group(1)) if m else 30.0


class Exit:
    def __init__(self, name, client):
        self.name, self.client, self.interval, self.ip, self.failures = name, client, 30.0, None, 0


def try_page(ex, page, store, todo):
    """One request through one exit. Returns seconds to wait before this exit's next request."""
    try:
        r = ex.client.get(API, params={"page": page})
    except httpx.HTTPError as e:  # dead exit (502 from the proxy), timeout
        todo.put(page)
        ex.failures += 1
        return 5.0
    ex.ip = ex.ip or r.headers.get("x-proxy-exit-ip", "direct")
    ex.interval = per_minute(r) + 0.3  # pace at this IP's own policy, with a small margin
    if r.status_code == 429:
        todo.put(page)
        wait = r.headers.get("retry-after", "")
        return float(wait) if wait.isdigit() else ex.interval
    if r.status_code != 200 or '"items"' not in r.text:
        todo.put(page)
        ex.failures += 1
        return ex.interval
    ex.failures = 0
    store.save(page, r)
    return ex.interval


def worker(ex, store, todo, stats):
    next_at = 0.0
    while ex.failures < 3:
        try:
            page = todo.get_nowait()
        except queue.Empty:
            return
        time.sleep(max(0.0, next_at - time.monotonic()))
        wait = try_page(ex, page, store, todo)
        next_at = time.monotonic() + wait
        with lock:
            stats["done"] = sum(1 for _ in store.dir.glob("*.json"))
            if stats["done"] >= stats["next_report"]:
                print(f"  {stats['done']} pages saved, {time.monotonic() - stats['t0']:.0f}s elapsed")
                stats["next_report"] += 50
    with lock:
        print(f"  exit {ex.name} ({ex.ip}) retired after repeated failures")


def discover(base, store, todo, tries=30):
    """One sticky session per distinct exit IP. Probes run in parallel and each fetches a real page (none wasted)."""
    candidates = [Exit(f"s{i}", httpx.Client(base_url=base, proxy=proxy_url(f"c08x{i}"), timeout=30)) for i in range(tries)]
    probes = [threading.Thread(target=lambda e: try_page(e, todo.get(), store, todo), args=(e,))
              for e in candidates if not todo.empty()]
    for t in probes:
        t.start()
    for t in probes:
        t.join()
    exits, ips = [], set()
    for ex in candidates:
        if ex.ip and ex.ip not in ips and ex.failures == 0:
            ips.add(ex.ip)
            exits.append(ex)
    return exits


def fetch(store, limit):
    base = os.environ["SCRAPEMART_URL"]
    last = limit or 1000
    todo = queue.Queue()
    for n in range(1, last + 1):
        if not store.done(n):
            todo.put(n)
    stats = {"t0": time.monotonic(), "done": 0, "next_report": 50}
    print(f"{todo.qsize()} pages to fetch")
    exits = discover(base, store, todo)
    exits.append(Exit("direct", httpx.Client(base_url=base, timeout=30)))
    print("exits:", [(e.ip or e.name, f"{60 / e.interval:.1f}/min") for e in exits],
          f"~{sum(60 / e.interval for e in exits):.0f} pages/min")
    threads = [threading.Thread(target=worker, args=(e, store, todo, stats)) for e in exits]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    missing = [n for n in range(1, last + 1) if not store.done(n)]
    print(f"done in {time.monotonic() - stats['t0']:.0f}s; missing pages: {missing or 'none'}")


def parse(store):
    products, rows, dupes, conflicts, bad_currency = {}, 0, 0, [], 0
    for rec in store.all():
        for it in json.loads(rec["body"])["items"]:
            rows += 1
            currency, price = price_to_minor(it["price"])  # '£22.45' -> ('GBP', 2245)
            bad_currency += currency != it["currency"]
            p = {"id": str(it["id"]), "title": clean_text(it["title"]), "currency": it["currency"], "price_minor": price,
                 "commission_bps": it["commission_bps"], "shipping_minor": it["shipping_minor"]}
            old = products.setdefault(p["id"], p)
            if old is not p:
                dupes += 1
                if old != p:
                    conflicts.append((rec["key"], old, p))
    n, path = store.write_output(products.values())
    print(f"{rows} rows, {n} unique products, {dupes} repeats, {bad_currency} symbol/currency mismatches -> {path}")
    if conflicts:
        print(f"WARNING {len(conflicts)} ids with differing values (kept first seen), e.g. {conflicts[:2]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["fetch", "parse"])
    ap.add_argument("--mode", default="practice", choices=["practice", "live"])
    ap.add_argument("--limit", type=int, default=5, help="pages; 0 = all 1,000")
    a = ap.parse_args()
    store = Store(CHALLENGE, a.mode)
    fetch(store, a.limit) if a.step == "fetch" else parse(store)
