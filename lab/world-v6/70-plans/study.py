"""Contracts frozen before optimization; recompute from raw native receipts."""
import argparse
import csv
import hashlib
import importlib.util
import io
import json
from collections import Counter
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "previous", ROOT / "../../world-v5/55-actions/study.py")
old = importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)
BUDGETS = {
    "main": (1500, 480, 5),
    "tight": (0, 240, 3),
    "room": (1500000, 800, 9),
    "attempts": (1500, 480, 9),
    "time": (1500, 800, 5),
    "money": (1500000, 480, 5),
}
HOLDOUT = "c4142157618318bc5fce45711752b99a4d37ea79b6d838ac951932bd16026f2f"
DEV = [
    ("Пирожки: общий черновик; анонс; гонорар", "joint,post,fee"),
    ("Свет у калитки: практика ремонт; встреча у дачи; общий черновик", "repair,meet,joint"),
    ("Плеер: купить наушники; практика электроника; анонс", "headphones,electronics,post"),
    ("Записная книжка: купить смартфон; общий черновик; практика планирование; гонорар",
     "smartphone,joint,planning,fee"),
    ("Поездка: встреча у кассы; общий черновик; гонорар; анонс", "meet,joint,fee,post"),
    ("Проба: урок выпечки", "prototype"),
    ("Хочу сделать зарядку", "exercise"),
    ("Ремонт: вернуть вчерашний день", "impossible"),
]
HEADER = """sample seed group mode status attempts owner failed peer paid background
meet refused missed buys fees proof digest sha256 decisions peer_commands
calendar minutes reserved""".split()


def build():
    raw = subprocess.check_output(
        ["cargo", "build", "--locked", "--message-format=json"], cwd=ROOT)
    return next(r["executable"] for r in map(json.loads, raw.splitlines())
                if r.get("target", {}).get("name") == "plan-budget" and r.get("executable"))


def validate(text, req, row, budget):
    """Use the old independent rubric only on unsplit laboratory runs."""
    money, time, commands = budget
    turns, ledger = row["trace"], row["ledger"]
    receipts = row["receipts"]
    assert [x[0] for x in receipts] == [x[0] for x in ledger["links"]]
    assert [x[0] for x in receipts] == sorted(set(x[0] for x in receipts))
    index = {r["at"]: r for r in turns}
    owner_events = [at for _, at, event in receipts
                    if event["type"] == "action_resolved" and event["id"] == 1]
    assert owner_events == [r["at"] for r in turns if r["choice"] is not None]
    assert len(turns) == 10
    legacy = row
    if "terminal" in row:
        n, ended, event = row["terminal"]
        assert n > 0 and event["type"] == "died" and event["id"] == 1
        assert all(t["choice"] is None for t in turns if t["at"] >= ended)
        assert all(seq < n and at < ended for seq, at, ev in receipts
                   if ev["id"] == 1 and ev["type"] == "action_resolved")
        assert ledger["slots"] == sum(t["at"] < ended for t in turns)
        # V5 inspect uses 'slots' as the length of the calendar, not the
        # count of R6 decisions. Adapt only that invariant for this call.
        # Keep events, trace, actual decision count and output hash intact.
        legacy = dict(row, ledger=dict(ledger, slots=len(turns)))
    else:
        assert ledger["slots"] == len(turns)
    fields = old.inspect(text, req, legacy)
    if legacy is not row:
        fields[-1] = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()
    paid = minutes = calendar = peers = attempts = 0
    for seq, at, ev in receipts:
        if ev["type"] == "effects":
            continue
        assert len(ev["actions"]) == 1
        act = ev["actions"][0]
        who = ev["id"]
        p, fx = act["primitive"], act["effects"]
        outflows = [-d["amount"] for _, d in fx if d["type"] == "cash" and d["amount"] < 0]
        assert act["minutes"] >= 0
        minutes += act["minutes"]
        if who == 1:
            t = index[at]
            assert t["choice"] == p
            assert t["paid"] == paid and t["attempts"] == attempts
            assert t["minutes"] == minutes - act["minutes"] + calendar
            assert (t["minutes"] + t["reserve"] + t["allow_minutes"] <= time
                    and t["paid"] + t["allow_cash"] <= money)
            assert 0 <= sum(outflows) <= t["allow_cash"]
            assert 0 <= act["minutes"] <= t["allow_minutes"]
            assert not outflows or p["kind"] in {"buy", "transfer", "initiative"}
            if p["kind"] == "leisure" and p["activity"] == "invite" and act["ok"]:
                if old.calendars(fx)[1]["booking"]:
                    calendar += 2 * 45
            paid += sum(outflows)
            attempts += 1
        else:
            assert not outflows and p["kind"] in {"project_reply", "contribute", "stop_project"}
            peers += 1
        assert paid <= money and minutes + calendar <= time and attempts <= commands
    assert ledger["paid"] == paid and ledger["attempts"] == attempts
    assert row["peer_commands"] == peers and row["calendar"] == calendar
    assert minutes + calendar == row["minutes"]
    assert row["minutes"] + row["reserved"] <= time
    assert len(turns) == len(index)
    return fields + [ledger["slots"], peers, calendar, row["minutes"], row["reserved"]]


def cases(dev):
    if dev:
        return 701001, DEV * 2
    data = (ROOT / "holdout.tsv").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(data).hexdigest() == HOLDOUT
    trial = [s.split("\t") for s in data.decode().splitlines()]
    assert len(trial) == len(set(t for t, _ in trial)) == 36
    return 707001, trial


def run(binary, dev, samples):
    start, goals = cases(dev)
    buffer = io.StringIO()
    table = csv.writer(buffer, delimiter="\t", lineterminator="\n")
    table.writerow(HEADER)
    for sample in samples:
        money, time, commands = budget = BUDGETS[sample]
        counts = {m: Counter() for m in "ABCD"}
        for i, (text, tags) in enumerate(goals):
            seed, req = start + i, set(tags.split(","))
            cmd = [binary, text, "--seed", str(seed), "--kopecks", str(money),
                   "--minutes", str(time), "--commands", str(commands)]
            if i % 3 == 1:
                cmd.append("--compete")
            cfg, contract, reports = json.loads(subprocess.check_output(cmd, cwd=ROOT))
            assert cfg["seed"] == seed and cfg["text"] == text
            assert cfg["cash"] == 60000 and cfg["compete"] == (i % 3 == 1)
            assert not cfg["split"] and cfg["cancel"] is None
            assert (cfg["kopecks"], cfg["minutes"], cfg["commands"]) == budget
            assert [r["mode"] for r in reports] == list("ABCD")
            assert set(contract["criteria"]) == req
            for report in reports:
                try:
                    fields = validate(text, req, report, budget)
                except Exception:
                    print("Mismatch", sample, seed, report["mode"], file=sys.stderr)
                    raise
                table.writerow([sample, seed, old.category(req)] + fields)
                counts[report["mode"]][report["completion"]] += 1
        print(sample, counts, file=sys.stderr, flush=True)
    return buffer.getvalue()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Use Python without -O")
    parser = argparse.ArgumentParser()
    parser.add_argument("sample", choices=["dev", "all", *BUDGETS])
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    dev = args.sample == "dev"
    samples = ["main", "tight", "room"] if dev else (
        list(BUDGETS) if args.sample == "all" else [args.sample])
    result = run(build(), dev, samples)
    if args.verify:
        saved = (ROOT / ("dev.tsv" if dev else "runs.tsv")).read_text(encoding="utf8").splitlines()
        saved = [saved[0]] + [s for s in saved[1:] if s.split("\t")[0] in samples]
        if result.splitlines() != saved:
            raise SystemExit("Rows or execution hashes differ")
        print("OK", args.sample, len(saved)-1)
    else:
        sys.stdout.write(result)
