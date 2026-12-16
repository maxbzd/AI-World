"""Reproduce only on new disposable simulated worlds; no player files."""
from collections import Counter
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import argparse
import json
import os
import sqlite3
import subprocess as sp

ROOT = Path(__file__).resolve().parents[3]


def check(condition, message):
    if not condition:
        raise ValueError(message)


def run(*args):
    # No settings from other labs or model providers.
    env = {k: v for k, v in os.environ.items() if not k.startswith("AIWORLD_")}
    return sp.check_output([str(x) for x in args], cwd=ROOT, env=env, text=True)


def read(file):
    check(file.is_file() and not Path(str(file) + "-wal").exists(), "not a closed save")
    with closing(sqlite3.connect(file.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        check(db.execute("pragma quick_check").fetchall() == [("ok",)], "database failure")
        events = db.execute("select seq,t,kind,subject,payload from events order by seq").fetchall()
        meta = db.execute("select key,value from meta order by key").fetchall()
    check(len(events) > 24 and all(r[0] == i for i, r in enumerate(events, 1)), "event gap")
    return events, meta


def effect(rows, seq, actor, minute, expected):
    _, t, kind, subject, raw = rows[seq - 1]
    body = json.loads(raw)
    check(t == minute and subject == actor == body["id"] and kind == "action_resolved", "wrong actor/time")
    effects = [d for a in body["actions"] if a["ok"] for who, d in a["effects"]
               if d["type"] == expected and who == actor]
    check(len(effects) == 1, f"{expected} missing or duplicated")
    return effects[0]


def audit_world(directory, stock, result):
    events, meta = read(stock)
    for file in ["legacy.db", "off.db", "on.db"]:
        check((events, meta) == read(directory / file), f"state mismatch {file}")
    fork, _ = read(directory / "copy.db")
    check(events == fork[:len(events)] and len(events) == result["legacy_events"], "prefix changed")
    t, writer, reader, seq = (result[k] for k in ["at_minute", "actor", "reader", "source_seq"])
    check(writer != reader and seq == len(events) + 1, "source sequence")
    post = effect(fork, seq, writer, t, "post")
    dm = effect(fork, seq, writer, t, "message")
    follow = effect(fork, result["follow_seq"], reader, t, "follow")
    future = effect(fork, result["scheduled_seq"], reader, t + 1, "post")
    check(post["id"] == result["target"]["id"] and "меридиан108" in post["text"], "wrong publication")
    check(reader != dm["to"] == result["dm_recipient"] and dm["text"] == "закрыто108", "private control")
    check(follow["target"] == writer and future["text"] == "завтра108", "follow or time mismatch")
    actions = [a for *_, kind, _, raw in events if kind == "action_resolved"
               for a in json.loads(raw)["actions"] if a["ok"]]
    effects = Counter(d["type"] for a in actions for _, d in a["effects"])
    result.update(
        all_actions_minutes=sum(a["minutes"] for a in actions),
        messages=effects["message"], relations=effects["relation"], follows=effects["follow"],
        legacy_rows_sha256=sha256(json.dumps([events, meta], ensure_ascii=False).encode()).hexdigest(),
        equal_copies=3,
    )


def audit_joint(file, result):
    events, _ = read(file)
    for label, name in [("source_seq", "create_site"), ("edited_seq", "rename"),
                        ("restored_seq", "visibility")]:
        _, minute, kind, _, raw = events[result[label] - 1]
        request = json.loads(raw)["record"]["request"]
        check(minute == result["at_minute"] and kind == "registry" and request["actor"] == result["actor"]
              and request["action"]["kind"] == name, "registry receipt mismatch")
    check(result["site"]["id"] == result["source_seq"], "wrong site")
    check(result["open_reopen_old_edited_private_reopen_restored_unbound"] == [1, 1, 0, 1, 0, 0, 1, 0],
          "unexpected grant")
    check(result["route_cost_minor_with_replays"] == 100 and not result["prototype_indexed"], "prototype or charge")


def verify(args):
    out = args.output.resolve()
    out.mkdir()
    for seed in args.seeds:
        stock = out / f"stock-{seed}.db"
        directory = out / f"world-{seed}"
        run(args.legacy.resolve(), "new", "--db", stock, "--seed", seed, "--residents", 24)
        run(args.legacy.resolve(), "run", "--db", stock, "--days", 14, "--mind", "mock")
        executable = args.index.resolve()
        first = [json.loads(line) for line in run(executable, "bench", seed).splitlines()]
        check([r["stage"] for r in first] == ["initial", "repeat", "sparse", "minute", "community", "restore"],
              "incomplete corpus run")
        check(first[0]["documents"] == 10000 and first[1]["sparse_retokenized"] == 0
              and first[2]["sparse_retokenized"] <= 100 and first[4]["removed"] > 0
              and first[3]["public"] == first[5]["public"], "failed controls")
        result = json.loads(run(executable, "world", seed, directory, stock))
        audit_world(directory, stock, result)
        rows = first + [result]
        if args.joint:
            db = out / f"joint-{seed}.db"
            joint = json.loads(run(args.joint.resolve(), seed, db))
            audit_joint(db, joint)
            rows.append(joint)
        for row in rows:
            check(row["seed"] == seed, "wrong seed")
            print(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ["legacy", "index", "joint", "output"]:
        parser.add_argument("--" + key, type=Path, required=key != "joint")
    parser.add_argument("--seeds", type=int, nargs="+", default=[108001])
    verify(parser.parse_args())
