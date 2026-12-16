"""Real simulated save/reload, CLI regression and visibility checks for №90.
Only temporary fictional saves. Run from the registered checkout, see README.
"""
from argparse import ArgumentParser
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory


def run(*args):
    result = subprocess.run(args, text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError((args, result.stdout[-500:], result.stderr[-2000:]))
    return result.stdout


def journal(db):
    con = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)
    try:
        for row in con.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"):
            yield row
    finally:
        con.close()


def digest(db):
    h = hashlib.sha256()
    count = 0
    for row in journal(db):
        h.update((json.dumps(row, separators=(",", ":")) + "\n").encode())
        count += 1
    return dict(events=count, sha256=h.hexdigest())


def altered(exe, db, path):
    # Controlled negative inputs for loader invariants on disposable lab copies.
    con = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)
    try:
        for field, transform in [
            ("principal", lambda x: 0),
            ("app_id", lambda x: 999),
            ("event_id", lambda x: x + 1),
            ("at_minute", lambda x: x + 1),
            ("alert", lambda x: not x),
            ("world_id", lambda x: "other"),
        ]:
            copy = path / ("copy-" + field + ".db")
            broken = sqlite3.connect(copy)
            try:
                con.backup(broken)
                seq, raw = broken.execute("SELECT seq,payload FROM events WHERE kind='boundary_v7' ORDER BY seq DESC LIMIT 1").fetchone()
                record = json.loads(raw)
                fields = record["record"]["request"] if field == "world_id" else record["record"]
                fields[field] = transform(fields[field])
                broken.execute("UPDATE events SET payload=? WHERE seq=?", (json.dumps(record), seq))
                broken.commit()
            finally:
                broken.close()
            run(exe, copy, "1", "1", "invalid")
    finally:
        con.close()


def exercise(stock, examples, seed, size, root):
    exe = examples / "social89"
    path = root / str(seed)
    path.mkdir()
    old, off, play = [path / (name + ".db") for name in ("old", "off", "play")]
    for app, db in [(stock, old), (examples / "social80", off)]:
        run(app, db, str(seed), str(size), "14")
    base = digest(old)
    assert base == digest(off) and base["events"] > size
    old_hash = hashlib.sha256(old.read_bytes()).digest()
    run(exe, old, str(seed), str(size), "old")
    assert digest(old) == base and hashlib.sha256(old.read_bytes()).digest() == old_hash
    natural = []
    for mode in ("muted", "listening"):
        candidate = path / (mode + ".db")
        run(exe, candidate, str(seed), str(size), mode)
        private = [row[2] for row in journal(candidate)
                   if row[2] in ("social_v7", "boundary_v7", "reaction_v7")]
        assert private == (["social_v7"] * 2 + (["boundary_v7"] if mode == "listening" else [])
                           + ["social_v7", "reaction_v7"])
        ordinary = [row[1:] for row in journal(candidate)
                    if row[2] not in ("social_v7", "boundary_v7", "reaction_v7")]
        assert sum(row[1] == "action_resolved" for row in ordinary) > 0
        natural.append(ordinary)
    assert natural[0] == natural[1]
    quiet = {"events": len(natural[0]), "actions": sum(r[1] == "action_resolved" for r in natural[0]),
             "sha256": hashlib.sha256(json.dumps(natural[0], separators=(",", ":")).encode()).hexdigest()}
    result = json.loads(run(exe, play, str(seed), str(size), "contract"))
    assert result["links"] == 7 and result["unique"] == 5
    expected = {result["like"]: "like", result["comment"]: "comment", result["reply"]: "reply"}
    actions = []
    for seq, at, kind, subject, raw in journal(play):
        if kind in ("social_v7", "reaction_v7", "boundary_v7"):
            assert subject is None
            record = json.loads(raw)["record"]
            assert record["event_id"] == seq and record["at_minute"] == at
            request = record["request"]
            assert request["expected_revision"] == seq - 1
            if seq in expected:
                assert request["kind"] == expected.pop(seq)
            if seq == result["reply"]:
                assert record["parent_id"] == result["comment"]
            if seq > result["initial"]:
                actions.append([seq, at, request["kind"]])
    assert not expected
    altered(exe, play, path)
    return dict(case=result, stock_equals_off=base, file_unchanged=True, muted_equals_listening=quiet,
                rejected_copies=6, event_trace=actions, replay=digest(play))


def main():
    if not __debug__:
        raise SystemExit("Run without -O: assertions are part of the acceptance checks.")
    p = ArgumentParser()
    p.add_argument("--stock", type=Path, required=True)
    p.add_argument("--examples", type=Path, required=True)
    p.add_argument("--holdout", action="store_true")
    args = p.parse_args()
    examples = args.examples.resolve()
    os.environ.pop("AIWORLD_SOCIAL", None)
    cases = [(8917, 16), (8941, 24)] if args.holdout else [(8901, 12)]
    with TemporaryDirectory(prefix="aiworld89-") as tmp:
        root = Path(tmp)
        for seed, size in cases:
            print(json.dumps(exercise(args.stock.resolve(), examples, seed, size, root), separators=(",", ":")), flush=True)
        seed = str(cases[-1][0])
        storm = json.loads(run(examples / "social89", root / "storm.db", seed, "1001", "storm"))
        assert storm["last_seq"] - storm["first_seq"] == 999 and storm["retries"] == 1000
        print(json.dumps(storm, separators=(",", ":")))


if __name__ == "__main__":
    main()
