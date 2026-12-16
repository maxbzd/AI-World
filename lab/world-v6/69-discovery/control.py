"""Recalculate #58, optionally repeat its preset club trials through the native judge."""
import argparse
import os
from pathlib import Path
import sys
import tempfile

LAB58 = Path(__file__).resolve().parents[2] / "world-v5" / "58-ideas"
sys.path.insert(0, str(LAB58))
import run as old
from verify import recount, rows
sys.path.remove(str(LAB58))


def control(native=False):
    published = LAB58 / "results"
    counts = recount(published)
    if counts != (219, [12181, 12930, 13038, 13171, 13079], 240, [48, 47, 47, 52, 47]):
        raise ValueError(f"#58 baseline changed: {counts}")
    print("Recount (club outcomes from TSV, not new events):", counts, flush=True)
    if not native:
        return
    target = Path(os.environ.get("CARGO_TARGET_DIR", old.ROOT / "target")).resolve()
    roster = list(rows(published / "club.tsv"))
    plans = [r["seed"] + " " + r["seats"].replace(",", " ") for r in roster]
    with tempfile.TemporaryDirectory(prefix="ideas58-") as td:
        _, judge = old.native(target, td)
        results = old.invoke(judge, "club", td, plans)
    for r, result in zip(roster, results, strict=True):
        if result.split() != [r[k] for k in ("initial", "attempts", "booked", "attended", "end")]:
            raise ValueError((r, result))
    print(len(results), "live native club trials reproduced (fixed plans, not source-world generation)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true")
    control(parser.parse_args().native)
