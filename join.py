"""Merge every challenge's upload-format file into one record per product.

python join.py [--mode practice|live]  ->  raw/<mode>/upload.jsonl
Reads raw/<mode>/<challenge>/<challenge>.jsonl (each challenge's partial records, keyed by id).

If two challenges give different values for the same field of the same product, nothing is written:
every conflict goes to raw/<mode>/conflicts.jsonl, a summary is printed, and the script exits with an error.
The last good upload.jsonl is left as it was. Fix the challenge's parse (e.g. the newest-listing rule), then rerun.
"""
import argparse
import sys
from collections import Counter

import orjson

from common.store import ROOT, write_jsonl

ap = argparse.ArgumentParser()
ap.add_argument("--mode", default="practice", choices=["practice", "live"])
mode = ap.parse_args().mode
out_dir = ROOT / mode

merged, origin, conflicts, sources = {}, {}, [], Counter()
for path in sorted(out_dir.glob("*/*.jsonl")):
    if path.stem != path.parent.name:  # only raw/<mode>/cXX/cXX.jsonl, not failed.jsonl etc.
        continue
    challenge = path.stem
    for line in path.read_bytes().splitlines():
        row = orjson.loads(line)
        sources[challenge] += 1
        out = merged.setdefault(row["id"], {})
        src = origin.setdefault(row["id"], {})
        for field, value in row.items():
            if field not in out:
                out[field], src[field] = value, challenge
            elif out[field] != value:
                conflicts.append({"id": row["id"], "field": field,
                                  "first": {"challenge": src[field], "value": out[field]},
                                  "other": {"challenge": challenge, "value": value}})

print("products per challenge:", dict(sources))
conflicts_path = out_dir / "conflicts.jsonl"
if conflicts:
    conflicts_path.write_bytes(b"".join(orjson.dumps(c) + b"\n" for c in conflicts))
    summary = Counter((c["field"], c["first"]["challenge"], c["other"]["challenge"]) for c in conflicts)
    print(f"REFUSED: {len(conflicts)} conflicting values; upload.jsonl NOT written (last good one kept).")
    for (field, a, b), count in summary.most_common():
        print(f"  {field}: {a} vs {b} -> {count} products")
    print(f"  details: {conflicts_path}")
    sys.exit(1)

conflicts_path.unlink(missing_ok=True)  # clear a stale report from an earlier run
n = write_jsonl(out_dir / "upload.jsonl", merged.values())
print(f"{n} merged products -> raw/{mode}/upload.jsonl")
