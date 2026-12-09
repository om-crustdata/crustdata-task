"""C04 Local stores: area context in cookies + short-lived access grant (flow from /stores/shop.js).

Per area: GET /stores/areas/<area>/select (store_ctx cookie) -> GET /stores/shop (csrf meta)
-> POST /stores/api/bootstrap with X-CSRF-Token (access_grant cookie, 5 min)
-> GET /stores/api/products[?cursor=] -> {area, items, next_cursor}, 20 items/page.
On 401 grant_expired: bootstrap again and retry the same cursor (what shop.js does).

python c04.py fetch [--limit 5]   # pages per area -> raw/<mode>/c04/<area>-<n>.json
python c04.py parse               # -> raw/<mode>/c04/c04.jsonl (upload format)
Add --mode live for a live run. --limit 0 = every page of every area.
A rerun skips finished areas and resumes an area from its last saved cursor while it's valid.
"""
import argparse
import base64
import json
import os
import re
import time

from dotenv import load_dotenv

from common.http import Client, FetchError
from common.parse import clean_text
from common.store import Store

load_dotenv()
CHALLENGE = "c04"
state = {"area": None, "csrf": None}  # the area we're in and its page's csrf token


def enter_area(session, area):
    """Select the area (sets store_ctx), read the csrf from the shop page, get an access grant."""
    for attempt in range(6):  # paced and 429-aware, like the Client (this bypasses it)
        time.sleep(1.0)
        r = session.get(f"/stores/areas/{area}/select")  # 303 -> /stores/shop, followed
        m = re.search(r'<meta name="csrf-token" content="([^"]+)"', r.text)
        if m:
            break
        wait = r.headers.get("retry-after", "")
        wait = int(wait) if wait.isdigit() else 2 ** attempt
        print(f"  select {area}: HTTP {r.status_code}, no csrf; retry in {wait}s")
        time.sleep(wait)
    else:
        raise FetchError(f"could not enter area {area}: HTTP {r.status_code}")
    state["area"] = area
    state["csrf"] = m.group(1)
    bootstrap(session)


def bootstrap(session):
    time.sleep(1.0)  # counts against the same 60/min limit
    r = session.post("/stores/api/bootstrap", headers={"X-CSRF-Token": state["csrf"]})
    if r.status_code != 200:  # csrf or session gone too: start the area over
        print(f"  bootstrap {r.status_code}; re-entering {state['area']}")
        enter_area(session, state["area"])


def refresh(session):
    """Client calls this on 401/403: grant expired, so get a new one."""
    print(f"  grant expired in {state['area']}; bootstrapping")
    bootstrap(session)


def is_page(response):
    return '"items"' in response.text


def cursor_alive(cursor):
    payload = cursor.split(".")[0]
    e = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))["e"]
    return e / 1000 > time.time() + 60


def resume_point(store, area):
    """(next page number, cursor), or (None, None) if the area is complete."""
    saved = sorted(int(p.stem.rsplit("-", 1)[1]) for p in store.dir.glob(f"{area}-*.json"))
    if not saved:
        return 0, None
    body = json.loads(json.loads(store.path(f"{area}-{saved[-1]}").read_bytes())["body"])
    cursor = body.get("next_cursor")
    if not cursor:
        return None, None
    return (saved[-1] + 1, cursor) if cursor_alive(cursor) else (0, None)


def fetch_area(store, client, area, limit):
    n, cursor = resume_point(store, area)
    if n is None:
        print(f"{area}: already complete")
        return
    enter_area(client.session, area)
    print(f"{area}: starting at page {n}" + (" (resumed)" if cursor else ""))
    while not (limit and n >= limit):
        r = client.get("/stores/api/products", params={"cursor": cursor} if cursor else None, check=is_page)
        body = r.json()
        assert body.get("area") == area, f"wrong area context: {body.get('area')} != {area}"
        store.save(f"{area}-{n}", r)
        n += 1
        if n % 50 == 0:
            print(f"  {area} page {n}")
        cursor = body.get("next_cursor")
        if not cursor:
            print(f"{area}: complete, {n} pages")
            return
    print(f"{area}: stopped at --limit {limit}")


def fetch(store, client, limit):
    r = client.get("/stores/")  # sets sid; lists the areas
    areas = re.findall(r'href="/stores/areas/([^/"]+)/select"', r.text)
    print("areas:", areas)
    for area in areas:  # one after another: selecting an area changes the session's context
        for attempt in range(3):
            try:
                fetch_area(store, client, area, limit)
                break
            except FetchError as e:
                store.fail(f"{area}-attempt-{attempt}", e)
                print(f"{area}: broke ({e}); retrying")


def parse(store):
    products, rows, dupes, conflicts, per_area = {}, 0, 0, [], {}
    for rec in store.all():
        body = json.loads(rec["body"])
        for it in body["items"]:
            rows += 1
            per_area[body["area"]] = per_area.get(body["area"], 0) + 1
            p = {
                "id": str(it["id"]),
                "title": clean_text(it["title"]),
                "currency": it["currency"],
                "price_minor": it["price_minor"],
                "store_stock": [{"store_id": s["store_id"], "qty": s["qty"]} for s in it["stores"]],
            }
            old = products.setdefault(p["id"], p)
            if old is not p:
                dupes += 1
                if old != p:
                    conflicts.append((rec["key"], old, p))
    n, path = store.write_output(products.values())
    print(f"{rows} rows {per_area}, {n} unique products, {dupes} repeats -> {path}")
    if conflicts:
        print(f"WARNING {len(conflicts)} ids with differing values (kept first seen), e.g. {conflicts[:2]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["fetch", "parse"])
    ap.add_argument("--mode", default="practice", choices=["practice", "live"])
    ap.add_argument("--limit", type=int, default=5, help="pages per area; 0 = all")
    a = ap.parse_args()
    store = Store(CHALLENGE, a.mode)
    if a.step == "fetch":
        fetch(store, Client(os.environ["SCRAPEMART_URL"], rate=1.0, refresh=refresh), a.limit)
    else:
        parse(store)
