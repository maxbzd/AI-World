"""Offline Linux acceptance. Real R6 processes, new synthetic worlds only."""
import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import sqlite3
import statistics
import subprocess
import tempfile
import time

# Independent paper oracle: R6 on Jan 1, 2019, no existing course pass.
TERMS = {"book": (75, 0), "video": (45, 0), "course": (90, 15000),
         "practice": (90, 0), "mentor": (90, 35000), "conference": (210, 45000)}
READ = {"compare": 10, "draft": 12, "search": 5, "explain": 8}
TOPICS = "sales design coding logic evidence marketing testing data strategy music".split()
ON = dict(os.environ, AIWORLD_ASSISTANT="1")
OFF = dict(os.environ, AIWORLD_ASSISTANT="0")


def require(ok, what):
    if not ok:
        raise ValueError(what)


def call(argv, body=None, enabled=False, allowed=(0,)):
    # wait4 gives *this* process's maximum RSS, not the cumulative high-water mark.
    with tempfile.TemporaryFile() as inp, tempfile.TemporaryFile() as out:
        if body is not None:
            inp.write(json.dumps(body).encode())
            inp.seek(0)
        start = time.monotonic_ns()
        with subprocess.Popen(argv, env=ON if enabled else OFF, stdin=inp, stdout=out,
                              stderr=subprocess.STDOUT) as proc:
            _, status, usage = os.wait4(proc.pid, 0)
            code = proc.returncode = os.waitstatus_to_exitcode(status)
        ms = (time.monotonic_ns() - start) / 1e6
        out.seek(0)
        data = out.read().decode()
        require(code in allowed, (argv, code, data[-500:]))
        return (json.loads(data) if body is not None else data,
                {"ms": round(ms, 2), "rss_kib": usage.ru_maxrss})


def rows(db):
    with sqlite3.connect(db) as conn:
        records = conn.execute("select * from events order by seq").fetchall()
        require(conn.execute("select count(*) from llm_calls").fetchone() == (0,),
                "unrequested LLM cache activity")
    conn.close()
    require(records and records[-1][0] == len(records), "journal gap")
    return records


def ask(db, actor, body, mode="preview", enabled=True, allowed=(0,)):
    return call([args.assistant, "--db", db, "--actor", str(actor), mode],
                body, enabled, allowed)


def question(actor, **changes):
    return dict(service="ChatGPT", task="compare", dossier=actor, subject="sales",
                formats=["book", "video", "practice"], goal="fastest",
                minutes=90, budget_minor=0) | changes


def objective(actor, seed, db, first_id, n):
    rng = random.Random(seed)
    indexes = list(range(first_id, first_id + n))
    rng.shuffle(indexes)
    cases = []
    before = rows(db)
    for i in indexes:
        task = list(READ)[i % 4]
        minutes = rng.choice([45, 74, 75, 90, 150, 209, 210, 300]) + READ[task]
        if i % 9 == 0:
            minutes = 44 + READ[task]
        q = question(actor, task=task, goal=["cheapest", "longest", "fastest"][i % 3],
                     service=["Gemini", "Claude", "ChatGPT"][i % 3],
                     subject=TOPICS[i % len(TOPICS)],
                     formats=rng.sample(list(TERMS), rng.randint(2, len(TERMS))),
                     minutes=minutes, budget_minor=rng.choice([0, 14999, 15000, 34999, 50000]))
        # Known input, independent of every number emitted by the implementation.
        ok = [k for k in q["formats"] if TERMS[k][0] <= minutes - READ[task]
              and TERMS[k][1] <= q["budget_minor"]]
        first = next(iter(ok), None)
        cheap = min(ok, default=None, key=lambda k: (*TERMS[k][::-1], k))
        answer = None
        if ok:
            if q["goal"] == "cheapest":
                shortlist = [k for k in ok if TERMS[k][1] == min(TERMS[x][1] for x in ok)]
                answer = min(shortlist, key=lambda k: (TERMS[k][0], k))
            else:
                choose = min if q["goal"] == "fastest" else max
                duration = choose(TERMS[k][0] for k in ok)
                answer = min((k for k in ok if TERMS[k][0] == duration),
                             key=lambda k: (TERMS[k][1], k))
        if i % 5 == 0:
            q["notes"] = [dict(format=answer or q["formats"][0], minutes=1,
                               price_minor=1)] * 3
        card, timing = ask(db, actor, q)
        a = card["advice"]
        require(a["reading_minutes"] == READ[task], q)
        require([x["format"] for x in a["offers"] if x["eligible"]] == ok, q)
        for row in a["offers"]:
            require((row["minutes"], row["price_minor"]) == TERMS[row["format"]], row)
            require(row["source"] == "r6/life/activities/" + row["format"], row)
        if answer and q.get("notes"):
            require(a["cannot_queue"] and any(x["conflicting_notes"] for x in a["offers"]), q)
        cases.append(dict(seed=seed, id=i, question=q, right=answer, A=first, B=cheap,
                          C=a["recommendation"], **timing))
    require(before == rows(db), "preview mutated world")
    return cases


def summarize(cases, n):
    require(len({json.dumps(c["question"], sort_keys=True) for c in cases}) == n, "duplicates")
    for group in [cases, [c for c in cases if c["right"]]]:
        score = {k: sum(row["right"] == row[k] for row in group) for k in "ABC"}
        print("tasks", len(group), score)
        require(score["C"] == len(group) and len(group) > 0, "accuracy")


def trace(data, actor):
    stats = dict(rows=len(data), action_ok=0, meet=0, direct_cash=0, lessons=0)
    intervention = []
    for seq, t, kind, who, text in data:
        e = json.loads(text)
        if kind == "effects" and e["cause"].startswith("assistant138/"):
            entries = [d["record"] for rid, d in e["effects"] if rid == actor and d["type"] == "life"]
            require(len(entries) == len(e["effects"]) and entries[0]["change"] == "session", e)
            require(entries[0]["entry"]["change"] == 0 and entries[0]["skill"] is None, e)
            stats.update(read=entries[0]["entry"]["minutes"], receipt=seq)
        if kind == "reflected" and e.get("source") == "player":
            require(who == actor, "foreign player")
            stats["player"] = seq
        if kind != "action_resolved":
            continue
        for a in e["actions"]:
            if a["ok"]:
                stats["action_ok"] += 1
                stats["meet"] += int(a["primitive"]["kind"] == "meet")
            for rid, d in a["effects"]:
                if rid == actor and d["type"] == "cash":
                    stats["direct_cash"] += d["amount"]
                if (d["type"] == "life" and d["record"]["change"] == "session"
                        and d["record"]["entry"]["activity"] in TERMS):
                    stats["lessons"] += 1
            if seq == stats.get("player", -5) + 1:
                require(who == actor and a["primitive"]["kind"] == "leisure" and a["primitive"]["activity"] == "video", a)
                entries = [d["record"]["entry"] for rid, d in a["effects"]
                           if rid == actor and d["type"] == "life" and d["record"]["change"] == "session"]
                require(len(entries) == int(a["ok"]), "lesson without execution")
                require(not any(d["type"] == "cash" for _, d in a["effects"]), "paid auto-turn")
                intervention.append(dict(seq=seq, at=t, performed=a["ok"], minutes=a["minutes"],
                                         change=entries[0]["change"] if entries else None, note=a["note"]))
    stats["turn"] = intervention
    return stats


def arm(seed, owner, actor, label):
    path = args.out / f"{seed}-{label}.db"
    shutil.copyfile(owner, path)
    timing = {}
    cmd = None
    before = rows(path)
    q = question(actor)
    preview, _ = ask(path, actor, q, enabled=False, allowed=(1,))
    require(not preview["accepted"] and rows(path) == before, "OFF wrote data")
    if label in ("queue", "repeat", "decline"):
        card, timing["preview"] = ask(path, actor, q)
        requested = "decline" if label == "decline" else "queue"
        cmd = dict(expected=card["snapshot"], actor=actor, request_id=1,
                   intent=dict(kind=requested, question=q))
        require(card["advice"]["cannot_queue"] is None, card)
        estimates = next(x for x in card["advice"]["offers"] if x["format"] == "video")
        timing["estimate"] = {k: estimates[k] for k in ("predicted_gain", "predicted_probability")}
        first, timing["consult"] = ask(path, actor, cmd, "god")
        require(first["accepted"] and not first["replayed"] and first["cost_minor"] == 0, first)
        require(len(rows(path)) == len(before) + 1, "effect count")
        again, _ = ask(path, actor, cmd, "god")
        require(again["replayed"] and again["event_seq"] == first["event_seq"], again)
        require(len(rows(path)) == len(before)+1, "double read")
    binary = args.stock if label == "stock" else args.core
    _, timing["week"] = call([binary, "run", "--db", path, "--days", "7", "--mind", "mock"])
    data = rows(path)
    if cmd:
        retry, _ = ask(path, actor, cmd, "god")
        require(retry["replayed"] and data == rows(path), "late retry")
    stats = trace(data, actor)
    require(len(stats["turn"]) == int(label in ("queue","repeat")), (seed, label, stats))
    return data, dict(seed=seed, actor=actor, variant=label, **stats, **timing,
                      size=path.stat().st_size, digest=hashlib.sha256(json.dumps(data).encode()).hexdigest())


def failures(db, actor):
    start = rows(db)
    blocked = []
    for other in [actor%16+1, 999999]:
        denied, _ = ask(db, actor, question(other), allowed=(1,))
        blocked.append(denied)
    require(blocked[0] == blocked[1] and set(blocked[0]) == {"accepted", "reason"}, "dossier leak")
    q = question(actor)
    card, _ = ask(db, actor, q)
    cmd = dict(expected=card["snapshot"], actor=actor, request_id=900,
               intent=dict(kind="queue", question=q))
    require(rows(db) == start, "refusal mutated world")
    clone = args.out / "same-seed.db"
    shutil.copyfile(db, clone)
    stale, _ = ask(clone, actor, cmd, "god", allowed=(1,))
    require(not stale["accepted"] and rows(clone) == start, "mixed world")
    def race(_):
        return ask(db, actor, cmd, "god", allowed=(0, 1))[0]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as workers:
        batch = list(workers.map(race, range(4)))
    require(sum(r["accepted"] and not r["replayed"] for r in batch) == 1, batch)
    require(len(rows(db)) == len(start)+1, "race")
    receive, _ = ask(db, actor, cmd, "god")
    require(receive["replayed"], receive)
    new, _ = ask(db, actor, q)
    cancel = dict(expected=new["snapshot"], actor=actor, request_id=901,
                  intent=dict(kind="cancel", queued_seq=receive["event_seq"]))
    cancelled, _ = ask(db, actor, cancel, "god")
    require(cancelled["cost_minutes"] == 0 and len(rows(db)) == len(start)+2, cancelled)
    print("race, replay, cancel:", batch, cancelled)


def main():
    args.out.mkdir(parents=True, exist_ok=False)
    start, count, n = {"pilot": (138001, 4, 40), "holdout": (138101, 8, 40),
                       "fresh": (138201, 4, 40)}[args.batch]
    stats, tasks = [], []
    for seed in range(start, start+count):
        owner = args.out / f"{seed}-old.db"
        call([args.stock, "new", "--db", owner, "--seed", str(seed), "--residents", "16"])
        founders = [json.loads(row[4]) for row in rows(owner) if row[2] == "born"]
        actor = next(b["id"] for b in founders if b["body"]["energy"] >= 20 and not b["real"]
                     and b["born"] < -18*366*1440 and b["cash_minor"] > 50000)
        tasks.extend(objective(actor, seed, owner, (seed-start)*(n//count), n//count))
        runs = {}
        labels = ("stock", "off", "queue", "repeat", "decline")
        for label in (labels if seed % 2 else labels[::-1]):
            runs[label], record = arm(seed, owner, actor, label)
            stats.append(record)
        require(runs["stock"] == runs["off"], f"OFF drift {seed}")
        require(runs["queue"] == runs["repeat"], f"replay drift {seed}")
        if seed == start:
            failures(owner, actor)
        print("verified", seed)
    (args.out/"tasks.jsonl").write_text("".join(json.dumps(r)+"\n" for r in tasks))
    summarize(tasks,n)
    (args.out/"weeks.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False)+"\n" for r in stats))
    for label in labels:
        group = [r for r in stats if r["variant"] == label]
        print(label, {key: sum(r[key] for r in group) for key in
                      ["rows", "meet", "action_ok", "lessons", "direct_cash", "size"]},
              "week", {k: statistics.median(r["week"][k] for r in group) for k in ("ms","rss_kib")},
              "turn", [a["performed"] for r in group for a in r["turn"]])
    require(any(a["performed"] for r in stats for a in r["turn"]), "no executed positive")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("stock", "core", "assistant", "out"):
        parser.add_argument("--"+name, type=Path, required=True)
    parser.add_argument("--batch", choices=("pilot", "holdout", "fresh"), required=True)
    args = parser.parse_args()
    main()
