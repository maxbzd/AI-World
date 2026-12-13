"""Produce a standalone interactive model card. No third-party packages."""
import argparse
import json
import random
from pathlib import Path

ROOT = Path(__file__).parent


def summarize(rows):
    totals = {k: sum(r[k] for r in rows) for k in ("improved", "lost", "gain", "minutes")}
    totals["formats"] = list(map(sum, zip(*(r["formats"] for r in rows))))
    totals["lessons"] = sum(totals["formats"])
    return totals


def report(directory, output):
    data = json.loads((directory / "evaluation.json").read_text())
    model = json.loads((directory / "study-v1.json").read_text())
    pairs = {}
    for line in (directory / "comparison.jsonl").read_text().splitlines():
        row = json.loads(line)
        pair = pairs.setdefault(row["seed"], {})
        if row["enabled"] in pair:
            raise ValueError("Duplicate simulation")
        pair[row["enabled"]] = row
    for seed, pair in pairs.items():
        if pair[True]["start"] != pair[False]["start"]:
            raise ValueError("Different initial conditions")
        if any(seed in split["seeds"] for split in data["splits"].values()):
            raise ValueError("Use new worlds to evaluate the policy")
    if not pairs:
        raise ValueError("No comparison worlds")
    counts = [summarize([p[k] for p in pairs.values()]) for k in [False, True]]
    wins = sum(p[True]["gain"] > p[False]["gain"] for p in pairs.values())
    # Re-sample matched worlds, never individual correlated chapters.
    diffs = [p[True]["gain"]-p[False]["gain"] for p in pairs.values()]
    rng = random.Random(14)
    means = sorted(sum(rng.choices(diffs, k=len(diffs))) / len(diffs) for _ in range(10000))
    interval = [means[250], means[9749]]
    inputs = dict(net=model, report=data, runs=counts, wins=wins, pairs=len(pairs), interval=interval)
    template = (ROOT / "report.html").read_text()
    output.write_text(template.replace("/*DATA*/null", json.dumps(inputs, allow_nan=False).replace("<",r"\u003c")))
    print(json.dumps({"runs":counts, "wins":wins, "pairs":len(pairs),"interval":interval}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--dir", type=Path, default=ROOT)
    args = parser.parse_args()
    report(args.dir, args.output)
