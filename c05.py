"""C05 Members: signed-in HTML. Catalog /members/catalog?page=N (100/page) + archive /members/archive?item=N (1/page, bonus).

Members data is limited per ACCOUNT (6 req/min, any IP, all sessions). The brief allows several accounts,
so requests rotate over every account: each account still waits 10.5 s between its own requests,
and N accounts give N requests per 10.5 s. One loop, no threads.
Accounts from .env: MEMBER_EMAIL/MEMBER_PASSWORD, plus TEST_EMAILS (comma-separated) with TEST_PASSWORD.
Sessions end without warning: a bounce to /members/signin means sign that account in again and retry.

python c05.py fetch [--limit 5]   # first N catalog pages + first N archive items -> raw/<mode>/c05/
python c05.py parse               # -> raw/<mode>/c05/c05.jsonl (upload format)
Add --mode live for a live run. --limit 0 = everything. Reruns skip saved pages.
"""
import argparse
import os
import re
from itertools import cycle

from dotenv import load_dotenv
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from common.http import Client, FetchError
from common.parse import clean_text, price_to_minor, rating_tenths
from common.store import Store

load_dotenv()
CHALLENGE = "c05"


def accounts():
    out = [(os.environ["MEMBER_EMAIL"], os.environ["MEMBER_PASSWORD"])]
    for email in filter(None, os.environ.get("TEST_EMAILS", "").split(",")):
        out.append((email.strip(), os.environ["TEST_PASSWORD"]))
    return out


def sign_in(acct):
    s = acct["client"].session
    r = s.get("/members/signin")
    csrf = re.search(r'name="csrf" value="([^"]+)"', r.text).group(1)  # hidden input in the sign-in form
    r = s.post("/members/signin", data={"csrf": csrf, "email": acct["email"], "password": acct["password"]})
    if "/members/signin" in str(r.url):
        raise FetchError(f"sign-in failed for {acct['email']}")


def get(acct, path):
    """Paced, 429-aware GET for one account; signs in again if the session has ended."""
    for _ in range(3):
        r = acct["client"].get(path)
        if "/members/signin" not in str(r.url):
            return r
        print(f"  session ended for {acct['email']}; signing in again")
        sign_in(acct)
    raise FetchError(f"kept bouncing to sign-in: {path}")


def total(html, pattern):
    """'page 1 of 51' / 'item 1 of 400' -> 51 / 400"""
    text = HTMLParser(html).css_first("main p.muted").text()
    return int(re.sub(r"\D", "", re.search(pattern, text).group(1)))


def fetch(store, limit):
    accts = [{"email": e, "password": p, "client": Client(os.environ["SCRAPEMART_URL"], rate=1 / 10.5)}
             for e, p in accounts()]
    for a in accts:
        sign_in(a)
    print(f"{len(accts)} accounts signed in -> ~{len(accts) * 60 / 10.5:.0f} req/min")
    turn = cycle(accts)

    first = get(next(turn), "/members/catalog?page=1")
    store.save("catalog-1", first)
    a = get(next(turn), "/members/archive?item=1")
    store.save("archive-1", a)
    pages, items = total(first.text, r"of ([\d,.\s]+)"), total(a.text, r"of ([\d,.\s]+)")
    if limit:
        pages, items = min(pages, limit), min(items, limit)
    jobs = [f"catalog-{n}" for n in range(2, pages + 1)] + [f"archive-{n}" for n in range(2, items + 1)]
    jobs = [j for j in jobs if not store.done(j)]
    print(f"catalog pages 1..{pages}, archive items 1..{items}: {len(jobs)} to fetch")

    for i, key in enumerate(jobs, 1):
        kind, n = key.split("-")
        path = f"/members/catalog?page={n}" if kind == "catalog" else f"/members/archive?item={n}"
        try:
            store.save(key, get(next(turn), path))
        except FetchError as e:
            store.fail(key, e)
        if i % 25 == 0:
            print(f"  {i}/{len(jobs)}")
    missing = [j for j in jobs if not store.done(j)]
    print("missing:", missing or "none")


def parse_card(card):
    pid = card.attributes["id"].removeprefix("p-")
    # the brand line holds the category span: "by X · <span category> · sold by <a seller>" or "Unbranded · ..."
    # (some cards have an extra "Members only" badge paragraph above the title)
    line = next(p for p in card.css("p.muted") if p.css_first("span.category"))
    head = clean_text(line.text()).split("·")[0].strip()
    assert head.startswith("by ") or head == "Unbranded", head
    reviews_line = clean_text(card.css("p.muted")[-1].text())
    reviews = re.match(r"★\s*([\d.,]+) out of 5 \(([\d.,\s]+) reviews?\)", reviews_line)
    assert reviews or reviews_line == "No reviews yet", reviews_line
    currency, member = price_to_minor(card.css_first("span.member-price").text())
    p = {
        "id": pid,
        "title": clean_text(card.css_first("h2").text()),
        "brand": head.removeprefix("by ") if head.startswith("by ") else None,
        "category": card.css_first("span.category").attributes["data-category"],
        "seller_id": line.css_first("a[href*='/sellers/']").attributes["href"].rsplit("/", 1)[1],
        "currency": currency,
        "member_price_minor": member,
        "rating": rating_tenths(reviews.group(1)) if reviews else None,
        "review_count": int(re.sub(r"\D", "", reviews.group(2))) if reviews else 0,
    }
    regular = card.css_first("p.price s")  # the crossed-out regular price
    if regular:
        p["price_minor"] = price_to_minor(regular.text())[1]
    return p


def parse(store):
    products, rows, dupes, conflicts, kinds = {}, 0, 0, [], {}
    for rec in store.all():
        kind = rec["key"].split("-")[0]
        for li in HTMLParser(rec["body"]).css("ul.grid > li"):
            if "product" not in li.attributes.get("class", "").split():
                print("skipped non-product", rec["key"], li.attributes.get("class"))
                continue
            rows += 1
            kinds[kind] = kinds.get(kind, 0) + 1
            p = parse_card(li)
            old = products.setdefault(p["id"], p)
            if old is not p:
                dupes += 1
                if old != p:
                    conflicts.append((rec["key"], old, p))
    n, path = store.write_output(products.values())
    print(f"{rows} rows {kinds}, {n} unique products, {dupes} repeats -> {path}")
    if conflicts:
        print(f"WARNING {len(conflicts)} ids with differing values (kept first seen), e.g. {conflicts[:2]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["fetch", "parse"])
    ap.add_argument("--mode", default="practice", choices=["practice", "live"])
    ap.add_argument("--limit", type=int, default=5, help="catalog pages and archive items; 0 = all")
    a = ap.parse_args()
    store = Store(CHALLENGE, a.mode)
    if a.step == "fetch":
        fetch(store, a.limit)
    else:
        parse(store)
