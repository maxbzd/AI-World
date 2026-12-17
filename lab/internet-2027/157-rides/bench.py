"""Linux owner/acceptance replay. Run from repository root. Only disposable saves."""
import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import time

parser = argparse.ArgumentParser()
parser.add_argument("stock", type=Path, help="stock aiworld at 5f3e190")
parser.add_argument("--holdout", action="store_true")
parser.add_argument("--target", type=Path,
                    default=Path(os.environ.get("CARGO_TARGET_DIR", "target")) / "debug")
args = parser.parse_args()
stock = args.stock.absolute()
current = args.target.absolute() / "aiworld"
cli = current.with_name("aiworld-rides")
lab = current.parent / "examples" / "rides157"
env = dict(os.environ, AIWORLD_SOCIAL="OFF")
env.pop("AIWORLD_RIDES", None)
enabled = dict(env, AIWORLD_RIDES="1")
seeds = range(157021, 157027) if args.holdout else range(157001, 157003)


def measured(command, variables):
    # Isolate each child RSS rather than inheriting a cumulative maximum.
    start = time.perf_counter_ns()
    with tempfile.TemporaryFile() as out:
        pid = os.posix_spawn(str(command[0]), list(map(str, command)), variables,
                             file_actions=[(os.POSIX_SPAWN_DUP2, out.fileno(), fd) for fd in (1, 2)])
        _, code, stats = os.wait4(pid, 0)
        elapsed = (time.perf_counter_ns() - start) // 1000
        out.seek(0)
        assert code == 0, out.read().decode()
    return [elapsed, stats.ru_maxrss]


def call(*cmd, refused=False, off=False):
    p = subprocess.run(list(map(str, cmd)), capture_output=True, text=True,
                       env=env if off else enabled)
    if refused:
        assert p.returncode == 1, (p.returncode, p.stdout, p.stderr)
        reply = json.loads(p.stderr)
        assert reply["accepted"] is False, reply
        return reply["reason"]
    assert p.returncode == 0, (cmd[0], p.stderr)
    return json.loads(p.stdout)


def rows(path, normalize=False):
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
        logs = db.execute("select seq,t,kind,subject,payload from events order by seq").fetchall()
    if normalize:
        for i, (seq, t, k, who, text) in enumerate(logs):
            if k == "ride_v1":
                obj = json.loads(text)
                if obj["entry"]["kind"] == "request":
                    obj["entry"]["command"]["stamp"]["world_id"] = "<local save>"
                    logs[i] = seq, t, k, who, json.dumps(obj, sort_keys=True)
    return logs


def workload(path, binary, seed):
    measured([binary, "new", "--db", path, "--residents", "24", "--seed", seed], env)
    stats = measured([binary, "run", "--db", path, "--days", "7", "--mind", "mock"], env)
    log = rows(path)
    assert not any(row[2] == "ride_v1" for row in log)
    return log, stats


def book(q, key, budget=None):
    a = q["quote"]
    return {"stamp": q["stamp"], "request_id": key, "actor": a["passenger"],
            "action": {"kind": "book", "quote": a,
                       "max_minor": a["amount_minor"] if budget is None else budget}}


def scenario(path, platform, seed, repetition):
    setup = call(lab, "setup", path, platform, "appointment")
    a = setup["actors"]
    rider, driver, other = (a[k] for k in ("rider", "driver", "other"))
    route = json.dumps(a["route"])

    def owner(*cmd, **kw):
        return call(cli, "--db", path, *cmd, **kw)

    def balances():
        return call(lab, "cash", path, rider, driver, a["service"])

    def commit(c, **kw):
        return owner("god", c["actor"], json.dumps(c), **kw)

    before = setup["balances"]
    status = owner("status")
    assert status["pending"] == []
    first = owner("quote", rider, route)
    q = first["quote"]
    assert (q["driver"], q["platform"], q["traffic_minutes"]) == (driver, platform, 16)
    assert q["meeting_at_risk"] == q["start"] + 35
    assert "лимита" in commit(book(first, "expensive", q["amount_minor"] - 1), refused=True)
    assert "выключены" in commit(book(first, "off"), refused=True, off=True)
    assert owner("status") == status and balances() == before
    # Two independent OS processes, same revision and available driver.
    fight = path.with_suffix(".race")
    shutil.copyfile(path, fight)
    def race(person):
        q2 = call(cli, "--db", fight, "quote", person, route)
        return book(q2, f"race-{person}")
    commands = [race(rider), race(other)]
    def write(c):
        p = subprocess.run([cli, "--db", fight, "god", str(c["actor"]), json.dumps(c)],
                           capture_output=True, text=True, env=enabled)
        return p.returncode, json.loads(p.stdout if p.returncode == 0 else p.stderr)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        answers = list(pool.map(write, commands))
    assert sorted(code for code, _ in answers) == [0, 1], answers
    loser = next(answer["reason"] for code, answer in answers if code)
    assert "Измен" in loser or "измен" in loser or "Устаревший" in loser, loser
    assert len(call(cli, "--db", fight, "status")["pending"]) == 1

    # Deterministic replay distinct from the OS race.
    ticket = commit(book(first, "cancel-me"))["event_refs"][0]
    owner("advance", 2)
    cur = owner("status")
    assert cur["pending"][0]["phase"] == "waiting"
    cancel = {"actor": rider, "stamp": cur["stamp"], "request_id": "cancel",
              "action": {"kind": "cancel", "ride": ticket}}
    ref = commit(cancel)
    assert commit(cancel)["event_refs"] == ref["event_refs"]
    assert owner("status")["pending"] == [] and balances() == before
    walk = path.with_suffix(".no-ride")
    shutil.copyfile(path, walk)
    latest = owner("quote", rider, route)
    q = latest["quote"]
    c = book(latest, "trip")
    assert "другой мир" in call(cli, "--db", walk, "god", rider, json.dumps(c), refused=True)
    call(cli, "--db", walk, "advance", q["arrival"] - q["start"])
    baseline = call(lab, "audit", walk)
    assert baseline["arrivals"] == []
    ref = commit(c)
    assert ref["cost_minutes"] == q["arrival"] - q["start"] == 44
    owner("advance", q["pickup"] - q["start"])
    assert owner("status")["pending"][0]["phase"] == "travelling"
    assert balances() == before
    arrival_stats = measured([cli, "--db", path, "advance", q["arrival"] - q["pickup"]], enabled)
    assert owner("status", off=True)["pending"] == []
    after = balances()
    charge, fee = q["amount_minor"], q["fee_minor"]
    delta = [v - u for u, v in zip(before, after)]
    assert delta == [-charge, charge - fee, fee], delta
    assert commit(c)["event_refs"] == ref["event_refs"] and balances() == after
    result = call(lab, "audit", path, off=True)
    event, = result["arrivals"]
    assert event["result"] == {"ride": ref["event_refs"][0], "outcome": "paid", "late_minutes": 11,
                               "amount_minor": charge, "fee_minor": fee}
    assert event["at"] == q["arrival"]
    assert result["attended_people"] <= baseline["attended_people"]
    return {"seed": seed, "platform": platform, "iteration": repetition,
            "rider": rider, "driver": driver, "service": a["service"],
            "book_seq": ref["event_refs"][0], "arrival_seq": event["seq"],
            "start": q["start"], "pickup": q["pickup"], "arrival": event["at"],
            "late": event["result"]["late_minutes"], "cash_delta": delta,
            "attended_people_change": result["attended_people"] - baseline["attended_people"],
            "arrival_us_rss_kib": arrival_stats, "added_bytes_vs_cancel": path.stat().st_size - walk.stat().st_size,
            "digest": result["digest"]}


def run(seed):
    with tempfile.TemporaryDirectory(prefix="ride157-") as tmp:
        d = Path(tmp)
        control, a = workload(d / "base", stock, seed)
        repeat, b = workload(d / "repeat", stock, seed)
        off, c = workload(d / "off", current, seed)
        assert control == repeat == off
        platform = "Uber" if seed % 2 else "Bolt"
        log = []
        for iteration in (1, 2):
            save = d / f"trip{iteration}.sim"
            shutil.copyfile(d / "base", save)
            try:
                result = scenario(save, platform, seed, iteration)
            except AssertionError as ex:
                if "Нет свободного владельца" in str(ex) or "Нет второго пассажира" in str(ex):
                    return {"seed": seed, "control": len(control), "excluded": str(ex)}
                raise
            log.append((result, rows(save, normalize=True)))
        assert log[0][1] == log[1][1] and log[0][0]["digest"] == log[1][0]["digest"]
        out = log[0][0]
        out.update({"control": len(control), "control_sha256": hashlib.sha256(repr(control).encode()).hexdigest(),
                    "us_rss_kib_base_repeat_off": [a, b, c], "control_bytes": (d / "base").stat().st_size,
                    "trip_rows": len(log[0][1]), "repeat": True})
        return out


if __name__ == "__main__":
    for seed in seeds:
        print(json.dumps(run(seed), ensure_ascii=False), flush=True)

