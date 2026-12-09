"""Quick C07 Clearance test.

/clearance/?page=N: HTML cards (some inside <details> "show more", which is just a native toggle, no JS).
Each page links its own /clearance/style.css?v=<random>: random class names, some of which hide cards
(honeypots) and some of which only LOOK like they hide them but are overridden by a more specific rule.
So: fetch the page's CSS, apply the cascade (specificity, then order) per card, keep only visible cards.
/clearance/last-chance/ sits behind a Cloudflare check: send a browser's cf_clearance cookie (CF_CLEARANCE in .env)
with the same user agent. The "Download the full catalog" link is hidden by the same CSS: a trap, never follow it.

python tests/c07/test-c07.py [pages]   # default 3, plus last-chance
"""
import json
import os
import re
import sys
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv
from selectolax.lexbor import LexborHTMLParser as HTMLParser

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
OUT = Path(__file__).parent / "out"
OUT.mkdir(exist_ok=True)
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"
s = httpx.Client(base_url=os.environ["SCRAPEMART_URL"], http2=True, timeout=20, headers={"user-agent": UA},
                 cookies={"cf_clearance": os.environ.get("CF_CLEARANCE", "")})


def get(path):
    time.sleep(1.05)  # 60 req/min
    r = s.get(path)
    print(f"  {r.status_code} {path} rl={r.headers.get('ratelimit-remaining')}")
    return r


def rules(css):
    """[(selector, specificity, order, {prop: value})] for each simple rule in the stylesheet."""
    out = []
    for i, (sels, body) in enumerate(re.findall(r"([^{}]+)\{([^}]*)\}", css)):
        decls = dict((k.strip().lower(), v.strip().lower()) for k, v in
                     (d.split(":", 1) for d in body.split(";") if ":" in d))
        for sel in sels.split(","):
            sel = sel.strip()
            if ":" in sel:  # :focus etc. never applies to a static page
                continue
            spec = (sel.count("#"), sel.count("."), len(re.findall(r"(?:^|[\s>+~])[a-z]+", sel)))
            out.append((sel, spec, i, decls))
    return out


def hidden_ids(tree, css_rules):
    """Ids of cards whose final (cascaded) style hides them."""
    style = {}  # node id -> {prop: (spec, order, value)}
    for sel, spec, order, decls in css_rules:
        for node in tree.css(sel):
            if node.tag != "li":
                continue
            cur = style.setdefault(node.attributes.get("id"), {})
            for prop, val in decls.items():
                if prop not in cur or (spec, order) >= cur[prop][:2]:
                    cur[prop] = (spec, order, val)
    hidden = set()
    for nid, props in style.items():
        v = {k: x[2] for k, x in props.items()}
        pos = v.get("position", "static")
        if (v.get("display") == "none" or v.get("visibility") == "hidden" or v.get("opacity") in ("0", "0.0")
                or "scale(0" in v.get("transform", "")
                or (v.get("height") in ("0", "0px") and v.get("overflow") == "hidden")
                or (pos in ("absolute", "fixed") and re.match(r"-\d{3,}", v.get("left", v.get("top", ""))))
                or "inset(50%" in v.get("clip-path", "")):
            hidden.add(nid)
    return hidden


def page(path, key):
    r = get(path)
    if r.status_code != 200:
        print("   blocked:", r.text[:120].replace("\n", " "))
        return
    (OUT / f"{key}.html").write_text(r.text)
    tree = HTMLParser(r.text)
    css_href = tree.css_first('link[href^="/clearance/style.css"]').attributes["href"]
    css = get(css_href).text
    (OUT / f"{key}.css").write_text(css)
    cards = tree.css("ul.grid > li.card")
    hid = hidden_ids(tree, rules(css))
    state = json.loads(tree.css_first("script#page-state").text())["items"]
    in_details = {li.attributes["id"] for li in tree.css("details ul.grid > li.card")}
    sponsored = {li.attributes["id"] for li in cards if "sponsored" in li.attributes.get("class", "").split()}
    print(f"   {len(cards)} cards: {len(hid)} hidden {sorted(hid)}, {len(in_details)} in <details>, "
          f"{len(sponsored)} sponsored, page-state {len(state)} items")
    return cards, hid


page("/clearance/", "page-1")
for n in range(2, int(sys.argv[1]) + 1 if len(sys.argv) > 1 else 4):
    page(f"/clearance/?page={n}", f"page-{n}")
print("last chance:")
page("/clearance/last-chance/", "last-chance")
