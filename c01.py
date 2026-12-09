"""C01 Browse: /browse/?page=N, 100 product cards per page, no sign-in. Rate limit 60/min.

python c01.py fetch [--limit 5]   # raw pages -> raw/<mode>/c01/<page>.json (rerun to resume)
python c01.py parse               # raw pages -> raw/<mode>/c01/c01.jsonl (upload format)
Add --mode live for a live run.
"""
import argparse
import os
import re

from dotenv import load_dotenv
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from common.http import Client, FetchError
from common.parse import clean_text, price_to_minor, rating_tenths
from common.store import Store

load_dotenv()
CHALLENGE = "c01"


def has_cards(response):
    return "card product" in response.text  # a 200 with no products is a soft block


def counts(html):
    """'100,000 products · page 1 of 1,021' -> (100000, 1021)"""
    text = HTMLParser(html).css_first("main p.muted").text()
    m = re.search(r"([\d,.\s]+) products .* of ([\d,.\s]+)", text)
    return int(re.sub(r"\D", "", m.group(1))), int(re.sub(r"\D", "", m.group(2)))


def parse_card(card):
    pid = card.attributes["id"].removeprefix("p-")
    link = card.css_first("h2 a")
    assert link.attributes["href"].endswith("/" + pid), pid  # card id and link must agree
    lines = [clean_text(p.text()) for p in card.css("p.muted")]
    # unknown formats stop the parse instead of silently becoming null
    assert lines[0].startswith("by ") or lines[0] == "Unbranded", lines[0]
    reviews = re.match(r"★\s*([\d.,]+) out of 5 \(([\d.,\s]+) reviews?\)", lines[-1])
    assert reviews or lines[-1] == "No reviews yet", lines[-1]
    currency, price = price_to_minor(card.css_first("p.price").text())
    return {
        "id": pid,
        "title": clean_text(link.text()),
        "brand": lines[0].removeprefix("by ") if lines[0].startswith("by ") else None,
        "category": card.css_first("span.category").attributes["data-category"],
        "seller_id": card.css_first("a[href*='/sellers/']").attributes["href"].rsplit("/", 1)[1],
        "currency": currency,
        "price_minor": price,
        "rating": rating_tenths(reviews.group(1)) if reviews else None,
        "review_count": int(re.sub(r"\D", "", reviews.group(2))) if reviews else 0,
    }


def fetch(store, client, limit):
    first = client.get("/browse/?page=1", check=has_cards)
    products, pages = counts(first.text)
    store.save(1, first)
    last = min(limit, pages) if limit else pages
    print(f"site: {products} products, {pages} pages; fetching 1..{last}")
    for n in range(2, last + 1):
        if store.done(n):
            continue
        if n % 50 == 0:
            print(f"  page {n}/{last}")
        try:
            store.save(n, client.get(f"/browse/?page={n}", check=has_cards))
        except FetchError as e:
            store.fail(n, e)  # rerun fetch to retry only the missing pages
    missing = [n for n in range(1, last + 1) if not store.done(n)]
    print("missing pages:", missing or "none")


def parse(store):
    products, cards, skipped, claimed, dupes, conflicts = {}, 0, [], None, 0, []
    for rec in store.all():
        tree = HTMLParser(rec["body"])
        claimed = claimed or counts(rec["body"])[0]
        for li in tree.css("ul.grid > li"):
            classes = li.attributes.get("class", "").split()
            if "product" not in classes or "sponsored" in classes or "sponsor" in li.text().lower():
                skipped.append((rec["key"], " ".join(classes)))  # ads and non-products stay out
                continue
            cards += 1
            p = parse_card(li)
            old = products.setdefault(p["id"], p)
            if old is not p:  # id seen before
                dupes += 1
                if old != p:  # same id, different values: a second listing, not page overlap
                    conflicts.append((rec["key"], old, p))
    n, path = store.write_output(products.values())
    print(f"{cards} cards, {n} unique products (site claims {claimed}), {dupes} repeats -> {path}")
    if conflicts:
        print(f"WARNING {len(conflicts)} ids with differing values (kept first seen), e.g. {conflicts[:2]}")
    if skipped:
        print(f"skipped {len(skipped)} non-product items, e.g. {skipped[:5]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["fetch", "parse"])
    ap.add_argument("--mode", default="practice", choices=["practice", "live"])
    ap.add_argument("--limit", type=int, default=5, help="pages to fetch; 0 = all")
    a = ap.parse_args()
    store = Store(CHALLENGE, a.mode)
    if a.step == "fetch":
        fetch(store, Client(os.environ["SCRAPEMART_URL"], rate=1.0), a.limit)
    else:
        parse(store)
