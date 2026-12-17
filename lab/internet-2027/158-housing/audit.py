"""Independent check of published receipts. Usage: python3 audit.py pilot|holdout evidence.json"""
import argparse
import json
from pathlib import Path


def need(ok, what):
    if not ok:
        raise ValueError(what)


def verify(d, seeds):
    cases = d["cases"]
    cli = d["cli"]
    need(sorted(s["seed"] for s in cases) == seeds, "missing/duplicate world")
    need(sorted(s["seed"] for s in cli) == seeds, "missing/duplicate CLI world")
    need(d["header"]["controls"] == dict(n=441, site_only_missed=301,
         flag_overblocked=140, interval_errors=0), "calendar oracle")
    total = {"control": 0, "visit": 0, "move": 0}
    rhs = {"visit": 0, "move": 0}
    for s in cases:
        a = s["actors"]
        key = s["seed"]
        need(s["repeat_equal"] and s["repeat"]["sha256"] == s["visit"]["sha256"], (key, "repeat"))
        for mode, rent, deposit in [("visit", 12000, 345), ("move", 142800, 5000)]:
            route = s[mode]
            book = route["booking"]
            rev = book["revision"]
            need(book["accepted"] and book["event_refs"] == [rev] and book["actor_change_minor"] == -rent-deposit,
                 (key, mode, "receipt"))
            arr, dep = route["steps"]
            need(rev < arr["seq"] < dep["seq"] and arr["minute"] < dep["minute"], (key, mode, "order"))
            for e, step, amount, person in [(arr, "arrive", rent, a["owner"]), (dep, "depart", deposit, a["guest"])]:
                need(e["record"] == dict(op="boundary", step=step, booking=rev, recipient=person, paid_minor=amount),
                     (key, mode, step))
            ds = [a["to"], a["from" if mode=="visit" else "to"]]
            need(route["districts"][:2] == ds and route["retained"][:2] == [True, True], (key, mode, "occupancy"))
            rhs[mode] += route["control_meets"]
        for mode in total:
            total[mode] += s[mode]["meets"]
    for k, v in total.items():
        need(d["summary"][k]["meets"] == v, (k, "meeting sum"))
    for k, v in rhs.items():
        need(d["summary"][k]["control_meets"] == v, (k, "cadence sum"))
    for c in cli:
        a=c["actors"]
        rev=c["booking"]
        need(a == next(r["actors"] for r in cases if r["seed"] == c["seed"]), (c["seed"], "CLI identity"))
        # Legacy pilot evidence lacks the field. New holdouts must link actual SQL records.
        if "boundary_booking_ids" in c or seeds != [158001,158002]:
            need(c.get("boundary_booking_ids") == [rev,rev], (c["seed"], "CLI source booking"))
        arr, dep = c["trace"]
        need(c["events"] == 7 and rev < arr[0] < dep[0] and arr[1] < dep[1], (c["seed"], "CLI ordering"))
        need(arr[2:] == ["arrive", 12000, a["owner"]] and dep[2:] == ["depart", 345, a["guest"]],
             (c["seed"], "CLI settlement"))
    return len(cases)


if __name__ == "__main__":
    p = argparse.ArgumentParser(__doc__)
    p.add_argument("group", choices=["pilot", "holdout"])
    p.add_argument("file", type=Path)
    args = p.parse_args()
    seeds = [158001,158002] if args.group=="pilot" else list(range(158011,158017))
    print(f"verified: {verify(json.loads(args.file.read_text()), seeds)} worlds")
