"""Independent rubric, expense reconciliation and deterministic replication."""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
from collections import Counter

ROOT = Path(__file__).resolve().parent
CONTROL = "97a2305b08fdfd14ef0ab0ef9a86e8ec4ae486e149921c1fd84e198d6a13c2d0"
DEV = [
    ("Речной путеводитель: общий черновик; анонс; гонорар", "joint,post,fee"),
    ("Ретро афиши: практика рисунок; общий черновик; встреча у кафе; гонорар",
     "drawing,joint,meet,fee"),
    ("Аудио воспоминаний района: встреча у парка; общий черновик; практика музыка; "
     "практика редактура; купить наушники; гонорар; анонс",
     "meet,joint,music,editing,headphones,fee,post"),
    ("Летние афиши: практика видеомонтаж; общий черновик; гонорар; анонс",
     "video,joint,fee,post"),
    ("Ручной переплёт: практика рукоделие; купить камеру; анонс", "craft,camera,post"),
    ("Проба: исследование дождя", "prototype"),
    ("Хочу отдохнуть", "relax"),
    ("Салют: достать звезду", "impossible"),
] * 3
SESSION = {"relax": 30, "exercise": 15, "sleep": 480}


def cargo():
    raw = subprocess.check_output(
        ["cargo", "build", "--locked", "--message-format=json"], cwd=ROOT)
    records = (json.loads(line) for line in raw.splitlines())
    return next(row["executable"] for row in records
                if row.get("target", {}).get("name") == "action-lab" and row.get("executable"))


def category(req):
    if req & SESSION.keys():
        return "session"
    for key in ("impossible", "prototype", "joint"):
        if key in req:
            return key
    return "solo"


def calendars(effects):
    return {i: d["record"] for i, d in effects
            if d["type"] == "life" and d["record"]["change"] == "calendar"}


def inspect(text, req, row):
    """Read the selected R6 events, not generated prose or the Rust Goal object."""
    title = text.partition(":")[0]
    turns = row["trace"]
    assert len(turns) == 10
    assert [turn["week"] for turn in turns] == list(range(1, 11))
    times = [turn["at"] for turn in turns]
    assert 0 < times[0] < 10080 and times == list(range(times[0], 100800, 10080))
    pending = {turn["at"]: turn["choice"] for turn in turns if turn["choice"]}
    attempts = len(pending)
    owner = peer = failed = paid = 0
    checked, invited, met, blocked, work = {}, set(), set(), set(), set()
    project = partner = pilot = booked = None
    n_meet = 0

    def mark(key):
        assert key in req and (key == "meet" or key not in checked), (key, req)
        checked[key] = seq

    for seq, at, ev in row["receipts"]:
        who = ev["id"]
        if ev["type"] == "effects":
            assert who == 1 and ev["cause"] == "Встреча" and booked["when"] == at
            guest = booked["guest"]
            cal = calendars(ev["effects"])
            assert set(cal) == {1, guest}
            for i, j in ((1, guest), (guest, 1)):
                assert cal[i]["other"] == j and cal[i]["booking"] is None
                assert cal[i]["attended"] != cal[i]["failed"]
            assert cal[1]["attended"] == cal[guest]["attended"]
            if cal[guest]["attended"]:
                mark("meet")
                met.add(guest)
                n_meet += 1
            else:
                blocked.add(guest)
            booked = None
            continue
        assert ev["type"] == "action_resolved"
        if who == 1:
            assert len(ev["actions"]) == 1 and ev["intent"] == "55/решение"
        for act in ev["actions"]:
            p = act["primitive"]
            k = p["kind"]
            fx = act["effects"]
            minutes = act["minutes"]
            cash = [(i, d["amount"]) for i, d in fx if d["type"] == "cash"]
            if who == 1:
                assert pending.pop(at) == p
                if not act["ok"]:
                    assert not fx
                    failed += minutes
                    continue
                debit = -sum(v for i, v in cash if i == 1)
                assert debit >= 0
                paid += debit
                owner += minutes
            elif k not in {"project_reply", "contribute", "stop_project"} or not act["ok"]:
                continue
            else:
                assert who == partner
                peer += minutes
            if k == "leisure" and p["activity"] == "invite":
                guest = p["who"]
                assert guest in (2, 3) and guest not in invited and booked is None
                invited.add(guest)
                cal = calendars(fx)
                assert cal[1]["other"] == guest and cal[guest]["other"] == 1
                assert cal[1]["booking"] == cal[guest]["booking"]
                booked = cal[1]["booking"]
                if booked:
                    assert booked["host"] == 1 and booked["guest"] == guest
                    assert booked["when"] > at and booked["place"] == p["text"]
                    assert "встреча " + p["text"] in text.lower().split(": ")[1].split("; ")
                else:
                    blocked.add(guest)
            elif k == "collaborate":
                assert not project and p["title"] == title and not work
                partner = p["with"]
                assert partner in (2, 3) and partner not in blocked
                assert "meet" not in req or partner in met
                assert any(i == 1 and d["type"] == "message" and d["to"] == partner
                           for i, d in fx)
            elif k == "project_reply":
                assert not project and who == partner and not work
                assert any(i == who and d["type"] == "message" and d["to"] == 1
                           for i, d in fx)
                if p["accept"]:
                    project = p["project"]
                else:
                    blocked.add(partner)
                    partner = None
            elif k == "contribute":
                assert p["project"] == project and who in (1, partner) and who not in work
                assert minutes == p["minutes"] == 120 and p["entry"].strip()
                assert any(i == who and d["type"] == "stat" and d["stat"] == "energy"
                           and d["d"] < 0 for i, d in fx)
                if who == 1:
                    assert req - {"joint", "fee", "post"} <= checked.keys()
                work.add(who)
                if work == {1, partner}:
                    mark("joint")
            elif k == "leisure" and p["activity"] == "practice":
                sessions = [d["record"]["entry"] for i, d in fx if i == 1
                            and d["type"] == "life" and d["record"]["change"] == "session"
                            and d["record"].get("skill") is not None]
                assert any(entry["activity"] == "practice" and entry["subject"] == p["subject"]
                           and entry["minutes"] == minutes == 90 and entry["at"] == at
                           for entry in sessions)
                mark(p["subject"])
            elif k == "buy":
                price = act["price"]
                assert price["minor"] > 0 and cash == [(1, -price["minor"])]
                assert any(i == 1 and d["type"] == "gain_item"
                           and d["category"] == p["category"] == price["category"]
                           and d["tier"] == p["tier"] == "standard" for i, d in fx)
                mark(p["category"])
            elif k == "transfer":
                assert "joint" in checked and p["to"] == partner and p["amount_minor"] == 1500
                assert cash == [(1, -1500), (partner, 1500)]
                mark("fee")
            elif k == "post":
                assert req - {"post"} <= checked.keys()
                assert any(i == 1 and d["type"] == "post" and title in d["text"]
                           and p["text"] == d["text"] for i, d in fx)
                mark("post")
            elif k == "spend_time" and p["activity"] in req:
                assert SESSION[p["activity"]] == minutes == p["minutes"]
                assert any(i == 1 and d["type"] == "stat" and d["stat"] == "energy"
                           for i, d in fx)
                mark(p["activity"])
            elif k == "initiative" and "prototype" in req:
                for i, d in fx:
                    if i != 1 or d["type"] != "initiative" or "Save" not in d["record"]:
                        continue
                    rec = d["record"]["Save"]
                    c, step = rec["card"], rec["step"]
                    assert c["owner"] == 1 and c["title"] == text
                    if p["action"]["op"] == "propose":
                        assert c["stage"] == "draft"
                        pilot = c["id"]
                    if c["stage"] == "prototype":
                        assert c["id"] == pilot == p["action"]["id"]
                        assert step["at"] == at and step["who"] == 1 and step["passed"]
                        assert step["cost_minor"] == debit
                        mark("prototype")

    assert not pending
    ledger = row["ledger"]
    assert owner == ledger["minutes"] and peer == ledger["peer_minutes"]
    assert failed == ledger["failed_minutes"] and paid == ledger["paid"]
    assert attempts == ledger["attempts"] and ledger["slots"] == 10
    assert set(ledger["refused"]) | set(ledger["missed"]) == blocked
    assert met == set(ledger["met"])
    assert checked == ledger["proof"], (checked, ledger["proof"])
    outcome = "full" if checked.keys() == req else ("partial" if checked else "none")
    assert outcome == row["completion"], (outcome, row["completion"])
    return [row["mode"], outcome, attempts, owner, failed, peer, paid, ledger["other_spend"],
            n_meet, len(ledger["refused"]), len(ledger["missed"]), ledger["buys"],
            ledger["fee_count"], ",".join(f"{k}:{v}" for k, v in sorted(checked.items())),
            row["digest"], hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()]


def study(binary, sample):
    if sample in ("control", "matched"):
        contents = (ROOT / "holdout.tsv").read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(contents).hexdigest() == CONTROL
        goals = [line.split("\t") for line in contents.decode().splitlines()]
        assert len(goals) == len({text for text, _ in goals}) == 36
        start = 555001
    else:
        goals, start = DEV, 55101
    limits = {}
    if sample == "matched":
        # Secondary, post-hoc sensitivity check, not the primary selection rule.
        rows = (ROOT / "control.tsv").read_text(encoding="utf8").splitlines()
        for rec in csv.DictReader(rows, delimiter="\t"):
            seed = int(rec["seed"])
            limits[seed] = min(limits.get(seed, 10), int(rec["attempts"]))
        assert set(limits) == set(range(start, start + len(goals)))
    out = io.StringIO()
    table = csv.writer(out, delimiter="\t", lineterminator="\n")
    table.writerow("seed group mode status attempts owner failed peer paid background "
                   "meet refused missed buys fees proof digest sha256".split())
    counts = {m: Counter() for m in "ABC"}
    for i, (text, tags) in enumerate(goals):
        seed = start + i
        req = set(tags.split(","))
        cmd = [binary, text, "--seed", str(seed), "--spend"]
        if limits:
            cmd.extend(["--limit", str(limits[seed])])
        if i % 3 == 1:
            cmd.append("--compete")
        cfg, _, results = json.loads(subprocess.check_output(cmd, cwd=ROOT))
        assert cfg["text"] == text and cfg["seed"] == seed and cfg["spend"]
        assert cfg["cash"] == 60000 and cfg["compete"] == (i % 3 == 1)
        assert [r["mode"] for r in results] == list("ABC")
        for row in results:
            try:
                fields = inspect(text, req, row)
                if limits:
                    assert row["ledger"]["attempts"] == limits[seed]
            except Exception:
                print("Check failed", seed, row["mode"], file=sys.stderr)
                raise
            table.writerow([seed, category(req)] + fields)
            counts[row["mode"]][row["completion"]] += 1
    print(sample, counts, file=sys.stderr)
    return out.getvalue()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Verification requires assertions; run without -O")
    parser = argparse.ArgumentParser()
    parser.add_argument("sample", choices=["dev", "control", "matched"])
    parser.add_argument("--verify", action="store_true", help="compare against committed table")
    args = parser.parse_args()
    report = study(cargo(), args.sample)
    if args.verify:
        expected = (ROOT / (args.sample + ".tsv")).read_text(encoding="utf8")
        if report != expected:
            raise SystemExit("Reproduction mismatch")
        print("OK", args.sample)
    else:
        sys.stdout.write(report)
