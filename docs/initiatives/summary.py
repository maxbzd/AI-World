"""Summarise the output of cargo run --example initiative_lab. Uses Python 3 only."""
import argparse
import json
from pathlib import Path
from statistics import median


def load(path):
    out = {}
    for line in path.read_text(encoding="utf8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        key = row["seed"]
        if key in out:
            raise ValueError(f"repeated seed {key}")
        out[key] = row
        if not (0 <= row["paid"] <= row["uses"]
                and 0 <= row["derivatives"] <= row["proposals"]
                and 0 <= row["published"] + row["stopped"] <= row["proposals"]
                and 0 <= row["teams"] <= row["proposals"]
                and 0 <= row["failed_trials"] <= row["trials"]
                and row["trials"] - row["failed_trials"] >= 3 * row["published"]):
            raise ValueError(f"invalid counters in seed {key}")
    if not out:
        raise ValueError("no worlds")
    return out


def describe(worlds):
    keys = ("proposals", "teams", "trials", "failed_trials", "published", "stopped",
            "uses", "paid", "derivatives")
    stats = {k: sum(w[k] for w in worlds.values()) for k in keys}
    stats["ongoing"] = stats["proposals"] - stats["published"] - stats["stopped"]
    stats["worlds"] = len(worlds)
    stats["worlds_with_team"] = sum(w["teams"] > 0 for w in worlds.values())
    stats["median_needs_per_world"] = median(w["needs"] for w in worlds.values())
    stats["teams_pct"] = (round(100 * stats["teams"] / stats["proposals"], 2)
                          if stats["proposals"] else None)
    return stats


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("files", type=Path, nargs="+")
    args = cli.parse_args()
    for path in args.files:
        print(path.name, json.dumps(describe(load(path)), ensure_ascii=False))
