"""Paired synthetic saves. No network, existing profiles or scheduled activity."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing

LAB = Path(__file__).resolve().parent
CASES = json.loads((LAB / "cases.json").read_text())
PILOT = [148001, 148002]
HOLD = list(range(148011, 148017))
MARKER = "AI World · личный шаг сервиса №148"

if not __debug__:
    raise SystemExit("Assertions are required")


def invoke(*args, enabled=False, fail=False):
    """wait4: per-process peak RSS in KiB on Linux; no shell or user code."""
    opts = {k: v for k, v in os.environ.items() if not k.startswith("AIWORLD_")}
    if enabled:
        opts["AIWORLD_COMPOSER"] = "1"
    with tempfile.TemporaryFile() as capture:
        begin = time.monotonic()
        with subprocess.Popen([str(x) for x in args], stdout=capture,
                              stderr=subprocess.STDOUT, env=opts) as process:
            _, status, used = os.wait4(process.pid, 0)
            process.returncode = os.waitstatus_to_exitcode(status)
        ms = round(1000 * (time.monotonic() - begin), 2)
        capture.seek(0)
        text = capture.read().decode("utf8")
    assert (process.returncode > 0 if fail else process.returncode == 0), (args[:2], text)
    return text, dict(ms=ms, rss_kib=used.ru_maxrss)


def journal(db):
    with closing(sqlite3.connect(f"file:{db}?mode=ro", uri=True)) as c:
        assert c.execute("PRAGMA quick_check").fetchone() == ("ok",)
        rows = []
        for seq, t, kind, subject, raw in c.execute("SELECT * FROM events ORDER BY seq"):
            assert seq == len(rows) + 1
            item = json.loads(raw)
            if kind == "composer_v1":
                # File-bound stale-copy guard differs per clone. The native
                # output, versions, sources, times and every other field must agree.
                item["record"]["request"]["world_id"] = "@local"
                del item["record"]["checksum"]
                raw = json.dumps(item, sort_keys=True)
            rows.append([seq, t, kind, subject, raw])
        clock, = c.execute("SELECT value FROM meta WHERE key='now'").fetchone()
        assert len(rows) == c.execute("SELECT seq FROM sqlite_sequence WHERE name='events'").fetchone()[0]
        return int(clock), rows


def digest(db):
    return hashlib.sha256(json.dumps(journal(db), separators=(",", ":")).encode()).hexdigest()


def measures(db, previous):
    minute, events = journal(db)
    assert minute == 7095 + 10080
    report = dict(events=len(events)-previous, ok_minutes=0, leisure_minutes=0,
                  calendar_met=0, meet_with_peer_effect=0, action_records=0)
    for _, _, kind, _, raw in events[previous:]:
        obj = json.loads(raw)
        if kind == "action_resolved":
            report["action_records"] += 1
            for action in obj["actions"]:
                if not action["ok"]:
                    continue
                p = action["primitive"]
                report["ok_minutes"] += action["minutes"]
                if p["kind"] in {"leisure", "spend_time"}:
                    report["leisure_minutes"] += action["minutes"]
                if p["kind"] == "meet" and any(who == p["who"] and d["type"] == "relation"
                                                  for who, d in action["effects"]):
                    report["meet_with_peer_effect"] += 1
        elif kind == "effects":
            report["calendar_met"] += int(any(
                d["type"] == "life" and d["record"]["change"] == "calendar" and d["record"]["attended"]
                for _, d in obj["effects"]))
    return report


def cli_trial(tool, source, tmp, actor, roster):
    db = tmp / "manual.db"
    shutil.copyfile(source, db)

    def cmd(who, *args, fail=False, enabled=True):
        return invoke(tool, "--db", db, "--actor", who, *args, fail=fail, enabled=enabled)[0]

    def read(who, *args):
        return json.loads(cmd(who, *args))

    def request(who, **intent):
        desk = read(who)
        return json.dumps(dict(world_id=desk["world_id"], actor=who, expected_revision=desk["revision"],
                               expected_minute=desk["now_minute"], request_id=f'q{desk["revision"]}', intent=intent))

    def act(who, **intent):
        value = read(who, "--god-json", request(who, **intent))
        assert value["accepted"] and value["reason"] == "Applied", value
        return value

    original = digest(db)
    assert "Disabled" in cmd(actor, enabled=False, fail=True)
    for c in CASES[-2:]:
        q = request(actor, kind="publish", spec=c["spec"], source=None)
        text = cmd(actor, "--god-json", q, fail=True)
        assert "Неподдерживаемый принцип" in text and c["spec"]["routes"][0]["output"]["kind"] in text
    assert digest(db) == original
    proposal = read(actor, "--proposal")
    assert proposal == read(actor, "--proposal") and digest(db) == original
    data = CASES[0]
    target = act(roster[0], kind="publish", spec=data["spec"], source=None)["target"]
    for who, role, units in data["pledges"]:
        act(roster[who-1], kind="pledge", target=target, role=role, units=units)
    step = read(actor)["cards"][0]["steps"][0]
    q = request(actor, kind="run", target=target, route="speak")
    before = read(actor, "--personal")
    result = json.loads(cmd(actor, "--god-json", q, fail=not step["available"]))
    after = read(actor, "--personal")
    assert result["accepted"] == step["available"]
    assert before["cash_minor"] == after["cash_minor"]
    if not result["accepted"]:
        assert before == after and result["reason"] == step["reason"]
        return result
    assert after["languages"]["pl"] > before["languages"].get("pl", 0.0)
    repeat = read(actor, "--god-json", q)
    assert repeat["reason"] == "Replayed" and repeat["event_refs"] == result["event_refs"]
    assert after == read(actor, "--personal")
    assert "Disabled" in cmd(actor, enabled=False, fail=True)
    _, records = journal(db)
    a, b = [json.loads(records[seq-1][4]) for seq in result["event_refs"]]
    assert b["intent"] == MARKER and b["id"] == actor
    return dict(proposal=proposal, before=before, result=result, after=after, sources=a["record"]["sources"],
                action=b, replay=repeat, denied=["atomic_title_exchange", "measure_sculpture_geometry"])


def campaign(cfg, seed, tmp, manual):
    prod = cfg.bin / "aiworld"
    cli = cfg.bin / "aiworld-composer"
    matrix = cfg.bin / "examples" / "composer148_matrix"
    db = tmp / "start.db"
    invoke(cfg.base, "new", "--db", db, "--residents", 16, "--seed", seed)
    raw, cost = invoke(matrix, tmp)
    trial = json.loads(raw)
    assert trial["seed"] == seed
    first = trial["cases"][0]["steps"][0]
    assert trial["direct"]["actor"] == first["actor"]
    if first["reason"] == "Applied":
        assert first["before_after"] == trial["direct"]["before_after"]
        assert first["minutes"] == trial["direct"]["minutes"]
    for i in range(1, 13):
        assert digest(tmp / f"case-{i}-0.db") == digest(tmp / f"case-{i}-1.db")
    for i in [11, 12]:
        assert trial["cases"][i-1]["reason"] == "UnsupportedPrinciple"
        assert digest(tmp / f"case-{i}-0.db") == digest(db)
    trial["matrix"] = cost
    start, rows = journal(db)
    assert start == 7095 and all(r[2] != "composer_v1" for r in rows)
    if manual:
        actor = trial["cases"][0]["steps"][0]["actor"]
        _, example = journal(tmp / "case-1-0.db")
        config = [json.loads(r[4])["record"]["request"] for r in example if r[2] == "composer_v1"]
        roster = [config[0]["actor"], config[1]["actor"], config[2]["actor"]]
        assert actor == roster[1]
        trial["cli"] = cli_trial(cli, db, tmp, actor, roster)
    # Replicate the exact seven-day continuation with no fork or reseeding.
    # Case 1 only, fixed before the run. Never replace an unavailable case.
    reports = {}
    for key, source, exe in [
            ("base", db, cfg.base), ("off", db, prod), ("off_again", db, prod),
            ("on", tmp / "case-1-0.db", prod), ("on_again", tmp / "case-1-1.db", prod)]:
        test = tmp / f"{key}.db"
        shutil.copyfile(source, test)
        count = len(journal(source)[1])
        _, timing = invoke(exe, "run", "--db", test, "--days", 7, "--parallel", 0)
        reports[key] = dict(sha256=digest(test), timing=timing, **measures(test, count))
    assert reports["base"]["sha256"] == reports["off"]["sha256"] == reports["off_again"]["sha256"]
    assert reports["on"]["sha256"] == reports["on_again"]["sha256"]
    trial["week"] = reports
    return trial


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", type=Path, required=True, help="aiworld binary at the unmodified base")
    ap.add_argument("--bin", type=Path, required=True, help="debug or release directory")
    ap.add_argument("--seeds", type=int, nargs="+", default=PILOT+HOLD)
    cfg = ap.parse_args()
    assert not os.path.samefile(cfg.base, cfg.bin / "aiworld")
    for index, seed in enumerate(cfg.seeds):
        with tempfile.TemporaryDirectory(prefix="matrix-148-") as scratch:
            print(json.dumps(campaign(cfg, seed, Path(scratch), index == 0),
                             sort_keys=True, ensure_ascii=False, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
