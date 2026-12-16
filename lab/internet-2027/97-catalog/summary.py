"""Collapse the eight real runs per seed into a diffable evidence table."""
import csv
import json
from pathlib import Path
import sys

from replay import check


def collect(path, seeds):
    lines = [json.loads(s) for s in Path(path).read_text().splitlines()]
    check(len(lines) == len(seeds) + 1 and "median_s" in lines[-1], "incomplete run")
    for seed, record in zip(seeds, lines[:-1]):
        check(record["seed"] == seed, "seed mismatch")
        runs = record["runs"]
        check(len(runs) == 8, "missing control")
        for name in ["baseline", "off", "same", "modern", "calendar", "empty", "start", "restart"]:
            v = runs[name]
            changed = name in ("start", "restart")
            check(v["journal_sha"] == runs["start" if changed else "baseline"]["journal_sha"],
                  "mismatched digest")
            check(v["now"] == 305280, "wrong clock")
            stage = v["monthly"]
            extra = [""] * 5
            if changed:
                check(v["start"] == [[14, 0, 1]] and len(stage) >= 6, "incomplete proof")
                extra = [14, stage[5][0], stage[5][2],
                         stage[6][0] if len(stage) > 6 else "", sum(row[-1] for row in stage)]
            yield [seed, name, v["events"], v["journal_sha"], v["reflections"],
                   v["meet_actions_with_relation"], v["deaths"],
                   v["simulation_s"], v["peak_rss"], *extra]


if __name__ == "__main__":
    training, holdout = sys.argv[1:]
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("seed variant events journal_sha256 reflections meet_with_relation deaths seconds "
                    "peak_rss_kib start_seq finish_seq quality income_seq income_minor".split())
    writer.writerows(collect(training, range(97001, 97004)))
    writer.writerows(collect(holdout, range(97501, 97505)))
