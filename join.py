"""Merge every challenge's upload-format file into one record per product.

python join.py [--mode practice|live]  ->  raw/<mode>/upload.jsonl
Reads raw/<mode>/<challenge>/<challenge>.jsonl (each challenge's partial records, keyed by id).
"""
import argparse
from collections import Counter

import orjson

from common.store import ROOT, write_jsonl

ap = argparse.ArgumentParser()
ap.add_argument("--mode", default="practice", choices=["practice", "live"])
mode = ap.parse_args().mode

merged, conflicts, sources = {}, Counter(), Counter()
for path in sorted((ROOT / mode).glob("*/*.jsonl")):
    if path.name == "failed.jsonl":
        continue
    for line in path.read_bytes().splitlines():
        row = orjson.loads(line)
        sources[path.stem] += 1
        out = merged.setdefault(row["id"], {})
        for field, value in row.items():
            if field in out and out[field] != value:
                conflicts[(field, path.stem)] += 1  # two challenges disagree: keep the first, report it
            else:
                out.setdefault(field, value)

n = write_jsonl(ROOT / mode / "upload.jsonl", merged.values())
print("products per challenge:", dict(sources))
print(f"{n} merged products -> raw/{mode}/upload.jsonl")
if conflicts:
    print("CONFLICTS (field, challenge):", dict(conflicts))
