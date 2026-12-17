#!/usr/bin/env python3
"""Run from the repository root. Never accepts or edits an existing save."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
from tempfile import TemporaryDirectory, TemporaryFile
import time


def invoke(*argv, enable=False, request=None, error=None):
    env = os.environ.copy()
    env.pop("AIWORLD_MODERATION", None)
    if enable:
        env["AIWORLD_MODERATION"] = "1"
    with TemporaryFile() as inp, TemporaryFile() as out, TemporaryFile() as err:
        if request is not None:
            inp.write(json.dumps(request).encode())
            inp.seek(0)
        start = time.monotonic()
        p = subprocess.Popen(argv, env=env, stdin=inp, stdout=out, stderr=err)
        _, status, ru = os.wait4(p.pid, 0)
        p.returncode = os.waitstatus_to_exitcode(status)
        elapsed = time.monotonic() - start
        err.seek(0)
        msg = err.read().decode()
        out.seek(0)
        body = out.read().decode()
    if error is not None:
        assert p.returncode and error in msg and not body, (argv, msg, body)
    elif p.returncode:
        raise RuntimeError((argv, msg, body))
    return body, {"ms": round(elapsed * 1000, 1), "rss_kib": ru.ru_maxrss}


def metrics(db):
    h = hashlib.sha256()
    mods = minutes = meets = actions = rows = attended = leisure = cash = 0
    with closing(sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)) as cx:
        assert cx.execute("pragma integrity_check").fetchall() == [("ok",)]
        for seq, t, kind, subject, raw in cx.execute(
                "select seq,t,kind,subject,payload from events order by seq"):
            rows += 1
            v = json.loads(raw)
            if kind == "moderation_v1":
                assert v["type"] == "moderation" and subject is None
                rec = v["record"]
                assert rec["request"]["expected_revision"] == seq - 1
                assert rec["request"]["expected_minute"] == t
                minutes += rec["cost_minutes"]
                mods += 1
                # Only identity-bound fields differ on a fresh copy.
                del rec["request"]["world_id"], rec["check"]
                raw = json.dumps(v, sort_keys=True)
            if kind == "action_resolved":
                for a in v["actions"]:
                    actions += bool(a["ok"])
                    if not a["ok"]:
                        continue
                    cash += sum(d["amount"] for _, d in a["effects"] if d["type"] == "cash")
                    kind_action = a["primitive"]["kind"]
                    if kind_action == "leisure":
                        leisure += a["minutes"]
                    if kind_action == "meet":
                        meets += 1
                        who = a["primitive"]["who"]
                        pairs = {(i, d["with"]) for i, d in a["effects"] if d["type"] == "relation"}
                        attended += {(who, v["id"]), (v["id"], who)} <= pairs
            h.update(json.dumps([seq, t, kind, subject, raw]).encode() + b"\n")
        now = int(cx.execute("select value from meta where key='now'").fetchone()[0])
    return dict(rows=rows, now=now, moderation=mods, minutes=minutes, ok=actions,
                meet_ok=meets, attended=attended, leisure=leisure, action_cash=cash, sha256=h.hexdigest())


def owner(b, db):
    existing = json.loads(invoke(b / "examples/moderation166", db, "owner", enable=True)[0])["state"]
    cli = [b / "aiworld-moderation", "--db", db]
    invoke(*cli, error="moderation_disabled")

    def status():
        return json.loads(invoke(*cli, enable=True)[0])

    key = status()["world_id"]

    def read(viewer, kind, deny=False, **query):
        before = status()
        request = dict(world_id=key, query=dict(kind=kind, **query))
        raw, _ = invoke(*cli, "--resident", str(viewer), enable=True, request=request,
                        error="unavailable" if deny else None)
        assert status() == before
        return None if deny else json.loads(raw)["data"]

    def write(actor, group, kind, **args):
        s = status()
        r = dict(actor=actor, group=group, request_id=f'cli-{s["revision"]}',
                 expected_revision=s["revision"], expected_minute=s["at_minute"],
                 world_id=key, action=dict(kind=kind, **args))
        command = [*cli, "--resident", str(actor), "--intervene"]
        if kind == "note":
            forged = json.loads(invoke(*cli, "--resident", "8", "--intervene",
                                       request=r, enable=True)[0])
            assert not forged["accepted"] and status() == s
            invoke(*cli, "--resident", str(actor), request=r, enable=True,
                   error="unknown field")
            assert status() == s
        first, replay = (json.loads(invoke(*command, request=r, enable=True)[0])
                         for _ in range(2))
        assert first["accepted"] and not first["replayed"] and first["cost_minutes"] > 0
        assert replay["accepted"] and replay["replayed"] and replay["cost_minutes"] == 0
        assert first["event_ids"] == replay["event_ids"] == [s["revision"] + 1]
        return first["event_ids"][0]

    assert len(read(7, "clubs")["clubs"]) == 3
    assert not read(8, "wall", group=3)["items"]
    other = write(2, 1, "note", text="Мастерская · летняя школа")
    separate = write(1, 2, "quote", source=other)
    assert read(7, "item", group=2, item=separate)["source"]["event"] == other
    item, quote = existing["source"], existing["quote"]
    case = write(4, 3, "report", item=quote, complaint="off_topic")
    read(8, "item", group=3, item=quote, deny=True)
    before = read(7, "item", group=3, item=quote)
    assert before["source"]["event"] == item
    assert read(5, "desk", group=3)["cases"][0]["can_decide"]
    decision = write(5, 3, "decide", case=case, finding="outside_topic")
    read(7, "item", group=3, item=quote, deny=True)
    assert read(3, "case", group=3, case=case)["can_appeal"]
    appeal = write(3, 3, "appeal", case=case)
    assert not read(5, "case", group=3, case=case)["can_review"]
    review = write(6, 3, "review", case=case, finding="on_topic")
    assert read(7, "item", group=3, item=quote) == before
    read(8, "item", group=3, item=quote, deny=True)
    read(8, "case", group=3, case=case, deny=True)
    case_card = read(3, "case", group=3, case=case)
    assert case_card["first"]["removed"] and not case_card["review"]["removed"]
    invoke(*cli, error="moderation_disabled")
    return dict(source=item, quote=quote, case=case, decision=decision, appeal=appeal,
                review=review, first=case_card["first"], final=case_card["review"])


def compare(observed):
    # Explicit policy counterfactuals for the *same* viewer and placement.
    # A, B and cached-quote are controls, not additional simulated runs.
    # (has source, viewer muted, pending, removal in force, expected visibility)
    cases = {
        "personal":          (1, 1, 0, 0, 0),
        "other":             (1, 0, 0, 0, 1),
        "false_pending":     (1, 0, 1, 0, 1),
        "false_decided":     (1, 0, 0, 0, 1),
        "strict_pending":    (1, 0, 1, 0, 1),
        "loose_pending":     (1, 0, 1, 0, 1),
        "strict":            (1, 0, 0, 1, 0),
        "loose":             (1, 0, 0, 0, 1),
        "contested":         (1, 0, 0, 1, 0),
        "restored_member":   (1, 0, 0, 0, 1),
        "restored_outsider": (0, 0, 0, 0, 0),
        "withdrawn":         (0, 0, 0, 0, 0),
    }
    assert observed.keys() == cases.keys()
    failures = {key: [] for key in ("personal", "automatic", "council", "cached")}
    for name, (access, muted, pending, removed, expected) in cases.items():
        personal = access and not muted
        outcomes = (personal, personal and not pending and not removed, observed[name],
                    not muted and not removed)
        for key, result in zip(failures, outcomes):
            if result != expected:
                failures[key].append(name)
    assert not failures["council"] and all(failures[k] for k in ("personal", "automatic", "cached"))
    return failures


def run(b, stock, folder, seed, owner_check):
    original = folder / "fresh.db"
    invoke(stock, "new", "--db", original, "--seed", str(seed), "--residents", "16")
    initial = metrics(original)
    assert initial["rows"] == 17 and initial["moderation"] == 0
    result = dict(seed=seed)
    if owner_check:
        result["owner"] = owner(b, shutil.copyfile(original, folder / "cli.db"))
    for name, program in [("stock", stock), ("off", b / "aiworld"),
                          ("active", b / "aiworld"), ("clubs", b / "aiworld"),
                          ("repeat", b / "aiworld")]:
        db = shutil.copyfile(original, folder / f"{name}.db")
        stats = {}
        if name in {"active", "repeat", "clubs"}:
            args = ["control", str(trace["state"]["minutes"])] if name == "clubs" else ["full"]
            raw, stats["setup"] = invoke(b / "examples/moderation166", db, *args, enable=True)
            outcome = json.loads(raw)
            if name == "active":
                trace = outcome
                result["policy_errors"] = compare(trace["state"]["observed"])
                assert trace["seed"] == seed and trace["state"]["cash_delta"] == 0
                if owner_check:
                    result["trace"] = trace
            elif name == "repeat":
                assert outcome == trace
            assert outcome["minute"] == trace["minute"]
        _, stats["week"] = invoke(program, "run", "--db", db, "--days", "7", "--parallel", "0")
        data = metrics(db)
        active = name in {"active", "repeat"}
        assert data["moderation"] == (len(trace["state"]["events"]) if active else 0)
        assert data["minutes"] == (trace["state"]["minutes"] if active else 0)
        if name == "off":
            assert data == result["stock"]["journal"]
        if name == "repeat":
            assert data == result["active"]["journal"]
        if name == "clubs":
            assert data["now"] == result["active"]["journal"]["now"]
        stats["journal"] = data
        result[name] = stats
    assert metrics(original) == initial
    return result


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("checks require Python without -O")
    parser = argparse.ArgumentParser()
    parser.add_argument("bin", type=Path)
    parser.add_argument("stock", type=Path)
    parser.add_argument("sample", choices=["pilot", "held", "clean"])
    args = parser.parse_args()
    seeds = {"pilot": [16601, 16602], "held": range(16611, 16619),
             "clean": range(16631, 16635)}[args.sample]
    for i, seed in enumerate(seeds):
        with TemporaryDirectory(prefix="mod166-") as tmp:
            result = run(args.bin.resolve(), args.stock.resolve(), Path(tmp).resolve(), seed, i == 0)
            print(json.dumps(result, ensure_ascii=False, separators=(",", ":")), flush=True)
