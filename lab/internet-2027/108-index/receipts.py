"""Second pass: challenge pinned evidence against the actual test journals.

Never modifies a save. This checks the specific controlled experiments, not
arbitrary user worlds or claims about natural reading.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from verify import check, effect, read


def exact(a, b, reason):
    # In particular, True is not an integer edition.
    check(json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True), reason)


def post(trace, rows, stock):
    seq = len(stock) + 1
    check(len(rows) >= seq and rows[:len(stock)] == stock, "publication missing")
    exact(trace["source_seq"], seq, "source")
    at = 14 * 1440
    exact(trace["at_minute"], at, "minute")
    entry = effect(rows, seq, trace["actor"], at, "post")
    exact(trace["target"], dict(world_id="index108.copy", kind="post", id=entry["id"],
                                version=1, app_id=8), "edition")
    check("меридиан108" in entry["text"], "not the designated post")
    exact(trace["follow_seq"], seq + 1, "follow receipt")
    follow = effect(rows, seq + 1, trace["reader"], at, "follow")
    exact(follow["target"], trace["actor"], "wrong writer")


def site(trace, rows):
    # One registry publication then the complete route lifecycle, contiguous.
    tail = [r for r in rows if r[2] in ("registry", "address")]
    check(len(tail) == 10, "transaction count")
    start, world, at = tail[0][0], "net108-joint", 200 * 1440
    exact(trace["world_id"], world, "world")
    exact(trace["at_minute"], at, "minute")
    # #92 ffd1e4f, registry/journal.rs::receipt: work IDs have their own high bit.
    exact(trace["app"], dict(world_id=world, kind="app", id=(1 << 52) + start, version=1),
          "prototype")
    page = dict(world_id=world, kind="site", id=start + 1, version=1)
    exact(trace["site"], page, "site edition")
    for label, n in [("source_seq", 1), ("edited_seq", 4), ("restored_seq", 7)]:
        exact(trace[label], start + n, label)
    reg, route, name = "registry", "address", "circle108.sim"
    expected = [
        (reg, "publish_work", None, {"visibility": "public", "work_id": 1}),
        (reg, "create_site", None, {"visibility": "public", "name": "Кружок108"}),
        (route, "register", name, {"amount_minor": 100, "days": 1}),
        (route, "bind", name, {"page": page}),
        (reg, "rename", page, {"name": "Майстерня108"}),
        (route, "bind", name, {"page": dict(page, version=2)}),
        (reg, "visibility", dict(page, version=2), {"visibility": "private"}),
        (reg, "visibility", dict(page, version=3), {"visibility": "public"}),
        (route, "bind", name, {"page": dict(page, version=4)}),
        (route, "unbind", name, {}),
    ]
    for i, ((seq, t, kind, _, raw), (layer, op, target, values)) in enumerate(zip(tail, expected)):
        exact((seq, t, kind), (start + i, at, layer), "sequence")
        req = json.loads(raw)["record"]["request"]
        exact((req["world_id"], req["expected_revision"], req["expected_minute"], req["actor"]),
              (world, seq - 1, at, trace["actor"]), "actor/revision")
        exact(req["target"], target, "previous edition")
        exact(req["action"]["kind"], op, "operation")
        for key, value in values.items():
            exact(req["action"]["payload"][key], value, key)
    exact(trace["route_cost_minor_with_replays"], 100, "cost")


def reject(checker, reason, *args):
    try:
        checker(*args)
    except ValueError as err:
        if str(err) == reason:
            return
        raise
    raise ValueError(f"accepted a forged trace: {reason}")


def audit(directory, entries):
    # Validate the positive case first; unrelated failure is not a rejection.
    for trace in entries:
        seed = trace["seed"]
        if trace["stage"] == "world":
            rows, _ = read(directory / f"world-{seed}" / "copy.db")
            stock, _ = read(directory / f"stock-{seed}.db")
            post(trace, rows, stock)
            reject(post, "publication missing", trace, stock, stock)
            for field, value in [("id", trace["target"]["id"] + 1), ("app_id", 1),
                                 ("world_id", "other"), ("kind", "document"),
                                 ("version", 2), ("version", True)]:
                bad = deepcopy(trace)
                bad["target"][field] = value
                reject(post, "edition", bad, rows, stock)
            print(seed, "post allowed; no publication + six forged references rejected")
        elif trace["stage"] == "joint":
            rows, _ = read(directory / f"joint-{seed}.db")
            site(trace, rows)
            bad = deepcopy(trace)
            bad["site"]["version"] = 4
            reject(site, "site edition", bad, rows)
            reject(site, "transaction count", trace, rows[:-1])
            reject(site, "transaction count", trace, rows + [rows[-1]])
            reject(site, "restored_seq", dict(trace, restored_seq=trace["restored_seq"] - 1), rows)
            print(seed, "site allowed; future version, missing/double unbind, wrong restoration rejected")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("directory", type=Path)
    cli.add_argument("jsonl", type=Path)
    cli.add_argument("--seeds", type=int, nargs="+", required=True)
    cli.add_argument("--joint", action="store_true")
    args = cli.parse_args()
    entries = [json.loads(s) for s in args.jsonl.read_text(encoding="utf-8").splitlines()]
    check(len(set(args.seeds)) == len(args.seeds), "reused seeds")
    stages = ["world", "joint"] if args.joint else ["world"]
    expected = [(seed, step) for seed in args.seeds for step in stages]
    exact([(r["seed"], r["stage"]) for r in entries if r["stage"] in ("world", "joint")],
          expected, "missing or duplicated world controls")
    audit(args.directory.resolve(), entries)
