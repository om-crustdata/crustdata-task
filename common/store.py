"""Files on disk, one folder per challenge and mode:

raw/<mode>/<challenge>/<key>.json         raw response (so parsing never needs a re-fetch)
raw/<mode>/<challenge>/<challenge>.jsonl  parsed products in upload format
raw/<mode>/<challenge>/failed.jsonl       keys that failed
"""
import base64
import os
from datetime import datetime, timezone
from pathlib import Path

import orjson

ROOT = Path(__file__).resolve().parent.parent / "raw"

# field names the upload accepts (from the brief); anything else gets the upload rejected
FIELDS = {
    "id", "title", "brand", "category", "seller_id", "currency", "price_minor", "deal_price_minor",
    "member_price_minor", "clearance_price_minor", "flash_price_minor", "business_price_minor",
    "app_price_minor", "lowest_offer_minor", "shipping_minor", "list_price_minor", "rating",
    "review_count", "promo_text", "editor_review", "sku", "tags", "store_stock", "variants",
    "condition", "commission_bps", "units_left", "sold_last_30d", "watchers", "min_order_qty",
    "loyalty_points", "offer_count", "status", "stock_deltas", "warehouses", "price_history",
    "partner_listing", "gtin", "weight_g", "dimensions_mm", "color", "material",
    "country_of_origin", "release_date", "warranty_months",
}


def now():
    return datetime.now(timezone.utc).isoformat()


def write_atomic(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)  # a crash never leaves a half-written file


def write_jsonl(path, rows):
    """Upload format: one product per line, string id, known fields only, each id once."""
    seen, lines = set(), []
    for row in rows:
        assert isinstance(row["id"], str), row
        assert row["id"] not in seen, f"duplicate id {row['id']}"
        assert set(row) <= FIELDS, f"unknown fields {set(row) - FIELDS}"
        seen.add(row["id"])
        lines.append(orjson.dumps(row))
    write_atomic(Path(path), b"\n".join(lines) + b"\n")
    return len(seen)


class Store:
    def __init__(self, challenge, mode="practice"):
        assert mode in ("practice", "live"), mode
        self.challenge = challenge
        self.dir = ROOT / mode / challenge
        self.dir.mkdir(parents=True, exist_ok=True)

    def path(self, key):
        return self.dir / f"{key}.json"

    def done(self, key):
        return self.path(key).exists()

    def save(self, key, response):
        """Keep the body as text. Never pass login/token responses here.
        The query string is dropped: it can carry cursors, nonces or signatures (the key says which page)."""
        record = {"key": str(key), "url": str(response.url).split("?")[0], "status": response.status_code,
                  "fetched_at": now()}
        if "protobuf" in response.headers.get("content-type", ""):  # binary body: keep exact bytes
            record["body_b64"] = base64.b64encode(response.content).decode()
        else:
            record["body"] = response.text
        write_atomic(self.path(key), orjson.dumps(record))

    def all(self):
        """Every saved raw record, for the parse step."""
        for path in sorted(self.dir.glob("*.json")):
            yield orjson.loads(path.read_bytes())

    def fail(self, key, error):
        with open(self.dir / "failed.jsonl", "ab") as f:
            f.write(orjson.dumps({"key": str(key), "error": str(error), "at": now()}) + b"\n")

    def write_output(self, rows):
        path = self.dir / f"{self.challenge}.jsonl"
        return write_jsonl(path, rows), path
