"""Save raw responses to disk, one JSON file per ID, so parsing never needs a re-fetch.

raw/practice/<challenge>/<id>.json
raw/live/<run_id>/<challenge>/<id>.json
"""
import base64
import hashlib
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import orjson

ROOT = Path(__file__).resolve().parent.parent / "raw"

# query params that look like secrets or signatures are never written to disk
SECRET_PARAM = re.compile(r"sig|token|key|secret|auth|nonce|session|hmac|code", re.I)


def clean_url(url):
    parts = urlsplit(str(url))
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not SECRET_PARAM.search(k)]
    return urlunsplit(parts._replace(query=urlencode(query)))


def filename(item_id):
    item_id = str(item_id)
    safe = re.sub(r"[^a-z0-9._-]", "_", item_id.lower())[:100]
    if safe != item_id:  # add a hash so "AB/1" and "ab_1" don't overwrite each other
        safe += "-" + hashlib.sha1(item_id.encode()).hexdigest()[:8]
    return safe + ".json"


class Store:
    def __init__(self, challenge, mode="practice", run_id=None):
        if mode == "practice":
            self.dir = ROOT / "practice" / challenge
        elif mode == "live" and run_id:
            self.dir = ROOT / "live" / run_id / challenge
        else:
            raise ValueError("mode must be 'practice', or 'live' with a run_id")
        self.dir.mkdir(parents=True, exist_ok=True)

    def path(self, item_id):
        return self.dir / filename(item_id)

    def done(self, item_id):
        return self.path(item_id).exists()

    def save(self, item_id, response):
        """Save a response from httpx or curl_cffi. Don't pass login/token responses here."""
        content = response.content
        content_type = response.headers.get("content-type", "")
        try:
            body, encoding = orjson.loads(content), "json"
        except orjson.JSONDecodeError:
            try:
                body, encoding = content.decode("utf-8"), "text"
            except UnicodeDecodeError:  # protobuf, images, fonts...
                body, encoding = base64.b64encode(content).decode(), "base64"

        record = {
            "id": str(item_id),
            "url": clean_url(response.url),
            "status": response.status_code,
            "content_type": content_type,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "encoding": encoding,
            "body": body,
        }
        path = self.path(item_id)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(orjson.dumps(record, option=orjson.OPT_INDENT_2))
        os.replace(tmp, path)  # atomic: a crash never leaves a half-written file

    def load(self, item_id):
        return orjson.loads(self.path(item_id).read_bytes())

    def all(self):
        """Every saved record, for the parse step."""
        for path in sorted(self.dir.glob("*.json")):
            yield orjson.loads(path.read_bytes())

    def fail(self, item_id, error):
        line = {"id": str(item_id), "error": str(error),
                "at": datetime.now(timezone.utc).isoformat()}
        with open(self.dir / "failed.jsonl", "ab") as f:
            f.write(orjson.dumps(line) + b"\n")


def body_bytes(record):
    """Original bytes of a base64 record (e.g. to decode protobuf)."""
    return base64.b64decode(record["body"])
