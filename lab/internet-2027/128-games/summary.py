"""Reduce measure.py JSONL without losing the individual cases."""
from pathlib import Path
import json
from statistics import median
import sys

from owner import require


def summarize(rows):
    require(len(rows) == len({r["seed"] for r in rows}) and all(r.get("integrity", r.get("all_checks", False)) for r in rows))
    out = {"seeds": [r["seed"] for r in rows],
           "complete": sum(r.get("complete", r.get("all_checks", False)) for r in rows),
           "blocked": [r["seed"] for r in rows if r.get("blocked")]}
    for mode in ("stock", "B"):
        out[mode] = {
            k: sum(r[mode].get(k, 0) for r in rows)
            for k in ("events", "charged_minor", "estimated_minor", "game_minutes",
                      "ordinary_records", "ordinary_minutes", "attendance_records")
        }
    for label in ("stock", "off", "off2", "B", "B2"):
        for key in ("ms", "rss_kib"):
            out[label + "_" + key] = round(median(r["timings30d"][label][key] for r in rows), 2)
    out["owner_ms"] = round(median(r["owner_ms"] for r in rows), 2)
    out["denials"] = sum(len(r["denials"]) for r in rows)
    return out


if __name__ == "__main__":
    all_rows = []
    for f in sys.argv[1:]:
        rows = [json.loads(line) for line in Path(f).read_text().splitlines() if line]
        all_rows += rows
        print(json.dumps(summarize(rows)))
    print(json.dumps(summarize(all_rows)))
