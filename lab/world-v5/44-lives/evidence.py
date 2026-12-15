"""Save measured pair-level outcomes without publishing names, diary text or save files."""
import csv
import json
from pathlib import Path
import sys


def read(path):
    rows = [json.loads(s) for s in Path(path).read_text(encoding="utf-8").splitlines()]
    assert len(rows) == len({pair["a"]["seed"] for pair in rows}) == 12
    for pair in rows:
        assert pair["matched"] and pair["a"]["seed"] == pair["b"]["seed"]
    return rows


def without_time(rows):
    return [{**pair, **{
        side: {k: v for k, v in pair[side].items() if k not in ("continuous_ms", "with_reload_ms")}
        for side in ("a", "b")}} for pair in rows]


def write(rows):
    out = csv.writer(sys.stdout, lineterminator="\n")
    fields = ["shift_minutes", "action_minutes", "vocation_minutes", "primary_net_uah",
              "creator_uah", "final_cash_uah", "refused_commands", "events",
              "continuous_ms", "with_reload_ms", "state", "events_hash"]
    out.writerow(["seed", "control", "arm", "initial", "changed", "decisions", "preparations",
                  "accepted", "rework"] + fields)
    for pair in rows:
        for side in ("a", "b"):
            d = pair[side]
            out.writerow([d["seed"], pair["matched"], side, d["initial"],
                          int(d["last"] != d["initial"]), len(d["decisions"]),
                          *d["attempts"], *(d[k] for k in fields)])


if __name__ == "__main__":
    first = read(sys.argv[1])
    if len(sys.argv) > 2:
        assert without_time(first) == without_time(read(sys.argv[2])), "repeat changed"
    write(first)
