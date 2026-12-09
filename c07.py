"""C07 Clearance: /clearance/?page=N (HTML cards) + /clearance/last-chance/ (behind a Cloudflare check).

Traps, and what we do (when in doubt, DROP: a missing product costs less than a poisoned one):
- Honeypot cards hidden by a per-page stylesheet (/clearance/style.css?v=<random>, random class names). We fetch each
  page's own CSS right after the page, run the CSS cascade per card, and drop every card that ends up hidden.
  Rules we can't evaluate also count as hiding for any card carrying their classes.
- Sponsored cards (class `sponsored` or a "Sponsored" label): dropped.
- <script id="page-state"> JSON disagrees with the visible prices: ignored. Only visible card text is used.
- "Download the full catalog" link: hidden by the same CSS, a trap. Never fetched.
- "Show more" is a native <details>: its cards are in the HTML and a visitor sees them on click, so they count.
- last-chance needs a browser's cf_clearance cookie (CF_CLEARANCE in .env) with the same user agent.
  After Go Live, pass the check in your browser and paste the fresh cookie into .env.

python c07.py fetch [--limit 5]   # page-N + css-N (+ last-chance) -> raw/<mode>/c07/
python c07.py parse               # -> raw/<mode>/c07/c07.jsonl (upload format)
Add --mode live for a live run. --limit 0 = all pages. Reruns skip pages already saved with their CSS.
"""
import argparse
import os
import re

import orjson

from dotenv import load_dotenv
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from common.http import Client, FetchError
from common.parse import clean_text, price_to_minor, rating_tenths
from common.store import Store

load_dotenv()
CHALLENGE = "c07"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"
CONDITIONS = {"new": "new", "open box": "open-box", "refurbished": "refurbished", "damaged packaging": "damaged-box"}


# ---------- fetch ----------

def css_href(html):
    link = HTMLParser(html).css_first('link[href^="/clearance/style.css"]')
    return link.attributes["href"] if link else None


def fetch_page(store, client, key, path):
    """The page, then its own stylesheet straight away (class names change on every load)."""
    r = client.get(path, check=lambda r: css_href(r.text) is not None)
    css = client.get(css_href(r.text))
    store.save(f"css-{key}", css)  # CSS first: a saved page always has its CSS
    store.save(key, r)
    return r


def fetch(store, client, limit):
    first = fetch_page(store, client, "page-1", "/clearance/")
    pages = int(re.sub(r"\D", "", re.search(r"of ([\d,.\s]+)", HTMLParser(first.text).css_first("main p.muted").text()).group(1)))
    last = min(limit, pages) if limit else pages
    print(f"site: {pages} pages; fetching 1..{last} (each page + its CSS)")
    for n in range(2, last + 1):
        if store.done(f"page-{n}") and store.done(f"css-page-{n}"):
            continue
        if n % 50 == 0:
            print(f"  page {n}/{last}")
        try:
            fetch_page(store, client, f"page-{n}", f"/clearance/?page={n}")
        except FetchError as e:
            store.fail(f"page-{n}", e)
    try:
        fetch_page(store, client, "last-chance", "/clearance/last-chance/")
        print("last-chance: ok")
    except FetchError as e:  # 403 = the Cloudflare check: cookie missing or expired
        store.fail("last-chance", e)
        print(f"last-chance FAILED ({e}): refresh CF_CLEARANCE in .env from your browser, then rerun fetch")
    missing = [n for n in range(1, last + 1) if not store.done(f"page-{n}")]
    print("missing pages:", missing or "none")


# ---------- visibility (CSS cascade) ----------

def css_rules(css):
    """[(selector, specificity, order, {prop: value})] for every rule.
    Only interactive states (:hover, :focus...) and pseudo-elements (::before) are skipped: they never hide a card
    on a page nobody touches. Structural ones like :nth-child DO apply and are evaluated."""
    out = []
    for order, (sels, body) in enumerate(re.findall(r"([^{}]+)\{([^}]*)\}", css)):
        decls = {k.strip().lower(): v.strip().lower() for k, v in (d.split(":", 1) for d in body.split(";") if ":" in d)}
        for sel in (x.strip() for x in sels.split(",")):
            if not sel or "::" in sel or re.search(r":(hover|focus|focus-within|focus-visible|active|visited|target)\b", sel):
                continue
            pseudo = len(re.findall(r"(?<!:):[a-z-]+", sel))
            spec = (sel.count("#"), sel.count(".") + sel.count("[") + pseudo, len(re.findall(r"(?:^|[\s>+~])[a-z]+", sel)))
            out.append((sel, spec, order, decls))
    return out


def hides(v):
    """True if these final property values make an element invisible to a visitor."""
    offscreen = re.compile(r"-\d{3,}")
    return (v.get("display") == "none" or v.get("visibility") in ("hidden", "collapse")
            or v.get("opacity", "1").strip() in ("0", "0.0", ".0", "0%")
            or "scale(0" in v.get("transform", "") or "scalex(0" in v.get("transform", "") or "scaley(0" in v.get("transform", "")
            or (v.get("height") in ("0", "0px") and v.get("overflow") in ("hidden", "clip"))
            or (v.get("width") in ("0", "0px") and v.get("overflow") in ("hidden", "clip"))
            or v.get("max-height") in ("0", "0px") or v.get("font-size") in ("0", "0px")
            or (v.get("position") in ("absolute", "fixed")
                and any(offscreen.match(v.get(side, "")) for side in ("left", "top", "right", "bottom")))
            or "inset(50%" in v.get("clip-path", "") or "rect(0" in v.get("clip", "")
            or offscreen.match(v.get("text-indent", "")) is not None)


def hidden_cards(tree, css):
    """Ids of cards a visitor can't see. Cascade: higher specificity wins, then the later rule."""
    final, cards = {}, tree.css("ul.grid > li.card")
    for sel, spec, order, decls in css_rules(css):
        try:
            matched = [n for n in tree.css(sel) if n.tag == "li"]
        except Exception:  # selector we can't evaluate: if it could hide, treat its classes as hiding
            if hides(decls):
                names = set(re.findall(r"\.([\w-]+)", sel))
                matched = [li for li in cards if names & set(li.attributes.get("class", "").split())]
            else:
                matched = []
        for node in matched:
            props = final.setdefault(node.attributes.get("id"), {})
            for prop, val in decls.items():
                if prop not in props or (spec, order) >= props[prop][:2]:
                    props[prop] = (spec, order, val)
    hidden = {nid for nid, props in final.items() if hides({k: x[2] for k, x in props.items()})}
    for li in cards:  # inline hiding, just in case
        style = li.attributes.get("style") or ""
        if "hidden" in li.attributes or li.attributes.get("aria-hidden") == "true" or (style and hides(dict(
                (k.strip().lower(), v.strip().lower()) for k, v in (d.split(":", 1) for d in style.split(";") if ":" in d)))):
            hidden.add(li.attributes.get("id"))
    return hidden


# ---------- parse ----------

def is_sponsored(li):
    return "sponsored" in li.attributes.get("class", "").lower().split() or any(
        clean_text(p.text()).lower() == "sponsored" for p in li.css("p, span, strong"))


def parse_card(li):
    pid = li.attributes["id"].removeprefix("p-")
    line = next(p for p in li.css("p.muted") if p.css_first("span.category"))
    head = clean_text(line.text()).split("·")[0].strip()
    assert head.startswith("by ") or head == "Unbranded", head
    reviews_line = clean_text(li.css("p.muted")[-1].text())
    reviews = re.match(r"★\s*([\d.,]+) out of 5 \(([\d.,\s]+) reviews?\)", reviews_line)
    assert reviews or reviews_line == "No reviews yet", reviews_line
    label = clean_text(li.css_first("span.condition").text()).lower()
    assert label in CONDITIONS, label
    currency, clearance = price_to_minor(li.css_first("span.clearance-price").text())
    p = {
        "id": pid,
        "title": clean_text(li.css_first("h2").text()),
        "brand": head.removeprefix("by ") if head.startswith("by ") else None,
        "category": li.css_first("span.category").attributes["data-category"],
        "seller_id": line.css_first("a[href*='/sellers/']").attributes["href"].rsplit("/", 1)[1],
        "currency": currency,
        "clearance_price_minor": clearance,
        "condition": CONDITIONS[label],
        "rating": rating_tenths(reviews.group(1)) if reviews else None,
        "review_count": int(re.sub(r"\D", "", reviews.group(2))) if reviews else 0,
    }
    regular = li.css_first("p.price s")
    if regular:
        p["price_minor"] = price_to_minor(regular.text())[1]
    return p


def parse(store):
    products, counts, conflicts = {}, {"visible": 0, "hidden": 0, "sponsored": 0, "repeats": 0}, []
    for rec in store.all():
        key = rec["key"]
        if key.startswith("css-"):
            continue
        css_path = store.path(f"css-{key}")
        if not css_path.exists():
            print(f"skipping {key}: no CSS saved, can't tell visible cards from honeypots")
            continue
        css = orjson.loads(css_path.read_bytes())["body"]
        tree = HTMLParser(rec["body"])
        hidden = hidden_cards(tree, css)
        for li in tree.css("ul.grid > li.card"):
            if li.attributes.get("id") in hidden:
                counts["hidden"] += 1
                continue
            if is_sponsored(li):
                counts["sponsored"] += 1
                continue
            counts["visible"] += 1
            p = parse_card(li)
            old = products.setdefault(p["id"], p)
            if old is not p:
                counts["repeats"] += 1
                if old != p:
                    conflicts.append((key, old, p))
    n, path = store.write_output(products.values())
    print(f"{counts}, {n} unique products -> {path}")
    if conflicts:
        print(f"WARNING {len(conflicts)} ids with differing values (kept first seen), e.g. {conflicts[:2]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["fetch", "parse"])
    ap.add_argument("--mode", default="practice", choices=["practice", "live"])
    ap.add_argument("--limit", type=int, default=5, help="pages; 0 = all")
    a = ap.parse_args()
    store = Store(CHALLENGE, a.mode)
    if a.step == "fetch":
        client = Client(os.environ["SCRAPEMART_URL"], rate=1.0)
        client.session.headers["user-agent"] = UA  # cf_clearance is tied to the browser's user agent
        client.session.cookies.set("cf_clearance", os.environ.get("CF_CLEARANCE", ""))
        fetch(store, client, a.limit)
    else:
        parse(store)
