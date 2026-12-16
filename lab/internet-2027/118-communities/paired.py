"""Normalize only random save identity, compare ordered R6 records and recount time."""
import argparse
import hashlib
import json
from pathlib import Path
import resource
import sqlite3
import subprocess
import tempfile


def run(exe, seed, mode, folder, ix):
    db = folder / f"{ix}.db"
    proc = subprocess.run([exe, db, str(seed), mode], capture_output=True, text=True)
    if proc.returncode:
        raise RuntimeError(f"{seed} {mode} failed: {proc.stderr}")
    row = json.loads(proc.stdout)
    digest = hashlib.sha256()
    events = 0
    arrivals = []
    scopes = set()
    channel, members, revoked, invited = set(), set(), set(), set()
    grants, latest = {}, {}
    audit = []
    with sqlite3.connect(db) as conn:
        for seq, t, kind, subject, payload in conn.execute("select * from events order by seq"):
            if kind == "community":
                assert subject is None
                events += 1
                data = json.loads(payload)
                rec = data["record"]
                assert rec["seq"] == seq and rec["version"] == 1
                op = rec["change"]
                if "Enable" in op:
                    scopes.add(op["Enable"])
                    op["Enable"] = "<scope>"
                if "Accepted" in op:
                    assert op["Accepted"]["world_id"] in scopes
                    req = op["Accepted"]
                    req["world_id"] = "<scope>"
                    person, command = req["actor"], req["action"]
                    act, args = command["kind"], command["payload"]
                    if act == "found":
                        assert seq == row["club"]
                        members.add(person)
                    else:
                        assert req["target"] == row["club"]
                    if act == "subscribe" and args["on"]:
                        channel.add(person)
                    if act == "join" and args["accept"]:
                        members.add(person)
                    if act == "voice" and not args["on"]:
                        revoked.add(args["person"])
                        latest.pop(args["person"], None)
                        audit.append([seq, "withdraw", args["person"]])
                    if act == "cancel":
                        assert args["meeting"] != row["meeting"]
                        audit.append([seq, "cancel", args["meeting"]])
                    if args.get("meeting") == row["meeting"]:
                        if act == "ask":
                            grants[seq] = args["person"]
                            invited.add(args["person"])
                        if act == "respond":
                            assert person in invited
                            latest[person] = args["answer"]
                            if args["answer"] != "yes" or t > 0:
                                audit.append([seq, args["answer"], person])
                if "Trigger" in op and "Decided" in op["Trigger"]["effect"]:
                    person = grants[op["Trigger"]["ticket"]]
                    latest[person] = op["Trigger"]["effect"]["Decided"]
                if "Trigger" in op and "Attended" in op["Trigger"]["effect"]:
                    arrivals.append((seq, t, op["Trigger"]["effect"]["Attended"]))
                payload = json.dumps(data, sort_keys=True)
            digest.update(json.dumps([seq, t, kind, subject, payload]).encode())
    if mode == "off":
        assert not arrivals and events == 0
    else:
        assert len(arrivals) == 1 and len(scopes) == 1
        source, at, persons = arrivals[0]
        assert source == row["source_seq"] and at == row["when"]
        assert row["arrived"] == len(persons) == len(set(persons))
        assert row["minutes"] == 30 * len(persons)
        assert row["channel"] == len(channel) == 50
        assert row["group"] == len(members) == 12
        assert invited <= members and not revoked.intersection(persons)
        for answer in ("yes", "later", "no"):
            assert row[answer] == list(latest.values()).count(answer)
        assert all(latest[who] == "yes" for who in persons)
        row.update(world_id=next(iter(scopes)), attended_ids=persons, decisions=audit)
        assert row["yes"] >= row["arrived"]
        if mode == "auto":
            assert row["yes"] + row["later"] + row["no"] == 11
        else:
            assert (row["yes"], row["arrived"]) == (4, 3)
            assert {r[1] for r in audit} == {"cancel", "later", "no", "withdraw", "yes"}
    return dict(row, events=events, sha256=digest.hexdigest(), db_bytes=db.stat().st_size,
                cumulative_child_peak_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("exe")
    p.add_argument("--first", type=int, default=118201)
    p.add_argument("--count", type=int, default=8)
    args = p.parse_args()
    assert args.count >= 1
    for seed in range(args.first, args.first + args.count):
        with tempfile.TemporaryDirectory() as d:
            variants = ["off", "script", "restart", "auto", "auto"]
            if seed % 2:
                variants.reverse()
            data = [run(args.exe, seed, m, Path(d), i) for i, m in enumerate(variants)]
            for modes in [{"script", "restart"}, {"auto"}]:
                twins = [r for r in data if r["mode"] in modes]
                assert len(twins) == 2
                for key in ["sha256", "digest", "money", "arrived", "source_seq"]:
                    assert twins[0][key] == twins[1][key], (seed, modes, key)
            for row in data:
                print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
