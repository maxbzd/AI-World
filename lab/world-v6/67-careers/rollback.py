"""Exercise a real CLI stop/reopen/disable sequence in ONE fresh synthetic DB."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

if not __debug__:
    sys.exit("Run without python -O")

exe = Path(sys.argv[1]).resolve(strict=True)
env = dict(os.environ, AIWORLD_IDENTITY="off", AIWORLD_CAREERS="one")
env.pop("AIWORLD_EVENINGS", None)


def run(command, *args):
    return subprocess.check_output(
        [exe, command, "--db", db, *map(str, args)], text=True, env=env)


def journal():
    conn = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)
    try:
        return conn.execute("select seq,t,payload from events order by seq").fetchall()
    finally:
        conn.close()


def receipts(rows):
    for seq, at, raw in rows:
        if '"type":"career"' not in raw:
            continue
        event = json.loads(raw)
        for action in event.get("actions", [event]):
            for _, delta in action.get("effects", []):
                if delta["type"] == "career":
                    yield seq, at, delta["record"]


with tempfile.TemporaryDirectory(prefix="career67-cli-") as folder:
    db = Path(folder).resolve() / "sandbox.db"
    run("new", "--residents", 48, "--seed", 67202)
    run("cast", "--brief", "realistic", "--mind", "mock")
    for day in range(30, 181, 30):
        run("run", "--days", 30, "--parallel", 0, "--mind", "mock")
        before = journal()
        held = {}
        for _, _, r in receipts(before):
            n, step = r["order"], r["step"]
            if isinstance(step, dict) and "Offer" in step:
                buyer, fee = r["movement"]
                assert fee < 0 and n not in held
                held[n] = [buyer, -fee]
            elif step == "Accept" or isinstance(step, dict) and "Cancel" in step:
                del held[n]
        if held:
            break
    assert held, "No open reserve to exercise; not proof of repayment"
    env["AIWORLD_CAREERS"] = "off"
    run("run", "--days", 1, "--parallel", 0, "--mind", "mock")
    after = journal()
    assert before == after[:len(before)]
    returns = list(receipts(after[len(before):]))
    assert len(returns) == len(held)
    for _, _, r in returns:
        assert r["step"]["Cancel"]["reason"] == "режим выключен"
        assert held[r["order"]] == r["movement"]
    assert {r["order"] for _, _, r in returns} == set(held)
    run("run", "--days", 7, "--parallel", 0, "--mind", "mock")
    again = journal()
    assert after == again[:len(after)] and not list(receipts(again[len(after):]))
    report = run("report", "--sample", 0)
    assert report == run("report", "--sample", 0)
    print(json.dumps({"seed": 67202, "day": day, "history_rows_preserved": len(before),
                      "refunded_to_client_minor": held, "duplicate_settlements": 0,
                      "reopen": report.splitlines()[0]}, ensure_ascii=False))
