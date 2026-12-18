"""Directed #176 regression from published open inputs. No candidate files are changed."""
import argparse
from copy import deepcopy
import importlib
import json
from pathlib import Path
import sys


def main():
    a = argparse.ArgumentParser()
    a.add_argument("original", type=Path)
    a.add_argument("fixed", type=Path)
    a.add_argument("supply", type=Path)
    x = a.parse_args()
    root = x.supply / "209/evidence"

    def rows(file):
        return [json.loads(line) for line in (root / (file + ".jsonl")).read_bytes().splitlines()]

    p, trials, public = (rows(s) for s in ("plan", "attempts", "public"))
    good = [i for i, value in enumerate(trials) if value["status"] == "ok"]
    first, second = good[:2]
    changes = {
        "incomplete_normalization": ("output", {"intent": "nonempty"}),
        "duplicate_attempt_id": ("attempt_id", trials[second]["attempt_id"]),
        "raw_normalized_mismatch": (
            "raw_output", json.dumps(dict(trials[first]["output"], first_step="Different first step"))
        ),
        "negative_latency": ("latency_ms", -1),
        "unproved_event_ref": ("event_refs", ["synthetic-no-event"]),
    }
    result = {}
    published = json.loads((x.original / "matrix.json").read_bytes())
    for label, directory in (("original", x.original), ("fixed", x.fixed)):
        for name in ("candidate", "assemble", "wire"):
            sys.modules.pop(name, None)
        sys.path.insert(0, str(directory.resolve()))
        try:
            candidate = importlib.import_module("candidate")
            invoke = (lambda y: candidate.pair(p, y)) if label == "original" else (
                lambda y: candidate.pair(p, y, public)
            )
            actual = invoke(trials)
            if len(trials) != 120 or actual != published["published_209"]:
                raise RuntimeError("candidate disagrees with unchanged 120-row baseline")
            seen = {}
            for name, (key, value) in changes.items():
                mutant = deepcopy(trials)
                mutant[first][key] = value
                try:
                    counted = invoke(mutant)
                except ValueError as e:
                    if label == "original":
                        raise
                    seen[name] = "rejected: " + str(e)
                else:
                    if label == "fixed" or counted != actual:
                        raise RuntimeError(f"{label}: unexpectedly accepted {name}")
                    seen[name] = "accepted unchanged"
            result[label] = seen
        finally:
            sys.path.pop(0)
    if (x.original / "matrix.json").read_bytes() != (x.fixed / "matrix.json").read_bytes():
        raise RuntimeError("published matrix changed")
    if (x.original / "evidence.json").read_bytes() != (x.fixed / "evidence.json").read_bytes():
        raise RuntimeError("documented execution evidence changed")
    print(json.dumps({"probes": result, "valid_rows": len(trials), "matrix_identical": True,
                      "evidence_identical": True}, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()

