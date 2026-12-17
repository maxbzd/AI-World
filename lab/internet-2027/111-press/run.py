"""Controlled, offline R6 play-through. Uses only disposable synthetic copies."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from collections import Counter
import sqlite3
import subprocess
import tempfile
import time

from audit import audit, compare, facts

ENV = {k: v for k, v in os.environ.items() if not k.startswith("AIWORLD_")}
ENV["AIWORLD_PRESS"] = "0"
ON = dict(ENV, AIWORLD_PRESS="1")


def cmd(*args, body=None, enabled=False, error=False, metrics=None):
    start = time.perf_counter()
    proc = subprocess.Popen([str(a) for a in args], env=ON if enabled else ENV,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if metrics is not None:
        # Only time 'run'; it has bounded output and takes no input. Do not use
        # inherited Python RSS as a measurement of the Rust binary.
        while proc.poll() is None:
            try:
                for line in Path(f"/proc/{proc.pid}/status").read_text().splitlines():
                    if line.startswith("VmHWM:"):
                        metrics["peak_kib"] = max(metrics["peak_kib"], int(line.split()[1]))
            except (FileNotFoundError, ProcessLookupError):
                pass
            time.sleep(0.001)
    stdout, stderr = proc.communicate(json.dumps(body, ensure_ascii=False).encode() if body else None)
    if metrics is not None:
        metrics["elapsed_ms"] += round(1000 * (time.perf_counter() - start), 2)
    if proc.returncode != (2 if error else 0):
        raise RuntimeError(f"{args[0]} {args[1:]}: {proc.returncode} {stderr.decode()[:700]}")
    return (stderr if error else stdout).decode()


def backup(src, dest):
    a, b = sqlite3.connect(src), sqlite3.connect(dest)
    try:
        a.backup(b)
    finally:
        a.close()
        b.close()


def events(db):
    con = sqlite3.connect(db)
    try:
        assert con.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        return [[seq, t, kind, who, json.loads(payload)] for seq, t, kind, who, payload in
                con.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq")]
    finally:
        con.close()


def journal_hash(rows):
    h = hashlib.sha256()
    for seq, t, kind, subject, payload in rows:
        if kind == "press_v1":
            # Host identity is deliberately different for each copy.
            payload = json.loads(json.dumps(payload))
            payload["record"]["request"]["world_id"] = "$COPY"
        h.update(json.dumps([seq, t, kind, subject, payload], ensure_ascii=False,
                            sort_keys=True, separators=(",", ":")).encode() + b"\n")
    return h.hexdigest()


def advance(binary, db, days, metrics=None):
    cmd(binary, "run", "--db", db, "--mind", "mock", "--parallel", 0, "--days", days,
        metrics=metrics)


def measure(target, db):
    return json.loads(cmd(target / "examples/press111_seed", db, "--measure"))


def effects(rows, staff, summary, metrics):
    other = meetings = refused = cash = 0
    ordinary = Counter()
    leisure = Counter()
    refusals = Counter()
    for seq, t, kind, subject, p in rows:
        for rec in [p, *p.get("actions", [])]:
            for who, d in rec.get("effects", []):
                if who not in staff:
                    continue
                if d["type"] == "cash":
                    cash += d["amount"]
                    # Group cash deltas by the actual resolved primitive, not by
                    # press timing. Payday and rent are NOT Delta::Cash.
                    ordinary[rec.get("primitive", {}).get("kind", kind)] += d["amount"]
                if d["type"] == "life":
                    r = d["record"]
                    if r["change"] == "session" and r["entry"]["activity"] not in ("work", "experience"):
                        other += r["entry"]["minutes"]
                        leisure[r["entry"]["activity"]] += r["entry"]["minutes"]
                    if r["change"] == "calendar" and r["attended"]:
                        meetings += 1
        if kind == "action_resolved" and p["id"] in staff:
            refused += sum(not a["ok"] for a in p["actions"])
            refusals.update(a["primitive"]["kind"] for a in p["actions"] if not a["ok"])
    assert sum(ordinary.values()) == cash and sum(leisure.values()) == other
    assert sum(refusals.values()) == refused and "press_v1" not in ordinary
    return dict(metrics, events=len(rows), journal=journal_hash(rows), digest=summary["digest"],
                staff_wallet_minor=sum(summary["wallet"][str(i)] for i in staff),
                staff_delta_cash_minor=cash, other_leisure_min=other, meetings_attended=meetings,
                cash_by_action_minor=dict(ordinary), leisure_by_activity_min=dict(leisure),
                refusals_by_action=dict(refusals), refused=refused, press_min=sum(e[2] for e in summary["work"]))


class Session:
    def __init__(self, db, target):
        self.base = [target / "aiworld-press", "--db", db]
        self.reload()

    def show(self, days=None, actor=None):
        args = self.base + ([] if actor is None else ["--god-as", actor]) + ["show"]
        if days:
            args += ["--days", days]
        return json.loads(cmd(*args, enabled=True))

    def reload(self):
        self.s = self.show()

    def submit(self, actor, op, deny=None, repeat=False, **kw):
        rev = self.s["revision"]
        req = dict(world_id=self.s["world_id"], expected_revision=rev,
                   expected_minute=self.s["now_minutes"], request_id=f"press-{rev}",
                   actor=actor, action=dict(kind=op, **kw))
        prefix = self.base + ["--god-as", actor, "send", "--confirm"]
        receipt = json.loads(cmd(*prefix, body=req, enabled=True, error=deny is not None))
        if deny is not None:
            assert receipt == dict(accepted=False, reason=deny), receipt
            assert self.show() == self.s
            return
        assert receipt == dict(accepted=True, reason="applied", event_refs=[rev+1],
                               revision=rev+1, cost_minutes=25 if op == "publish" else 0,
                               amount_minor=0), receipt
        self.s["revision"] += 1
        if repeat:
            replay = json.loads(cmd(*prefix, body=req, enabled=True))
            assert replay == dict(receipt, reason="replayed", cost_minutes=0)
            conflict = dict(req, action=dict(kind="withdraw", article=kw["article"]))
            refusal = json.loads(cmd(*prefix, body=conflict, enabled=True, error=True))
            assert refusal == dict(accepted=False, reason="request conflict")
        return rev + 1


def scheduled(db, target, actors, metrics):
    shell = Session(db, target)
    submit = shell.submit
    assert not shell.s.get("desk")
    assert json.loads(cmd(*shell.base, "show", error=True))["accepted"] is False
    source = [g["source"] for g in shell.s["groups"]]
    assert [s["firm"] for s in source] == actors["firms"]
    who = actors["staff"]
    hero = actors["founder"]
    story = []
    for i, (pub, title, copy) in enumerate([
        ("Районный блог", "Ещё одна мастерская", "Ждём поставок к среде."),
        ("Вестник двора", "Кому нужен ремонт?", "Посмотрим, хватит ли спроса."),
        ("Утренний лист", "Шанс для соседей", "Соседи смогут сравнить предложения."),
        ("Голос улицы", "Ещё одна мастерская", "В другой мастерской будут консультации."),
    ]):
        writer, reviewer = who[i], who[4 + i % 2]
        outlet = submit(writer, "open", reviewer=reviewer, name=pub)
        article = submit(writer, "gather", outlet=outlet, source=source[int(i == 3)],
                         notes=f"private_notes_{i}")
        submit(writer, "ask", article=article, question=f"private_question_{i}")
        if i == 0:
            assert "private_question_0" in json.dumps(shell.show(actor=hero))
            assert "private_notes_0" not in json.dumps(shell.show(actor=hero))
            assert "desk" not in shell.show(actor=who[3])
        submit(hero, "respond", article=article, public_quote=None if i == 0 else f"Ответ {i}")
        draft = submit(writer, "edit", article=article, title=title, copy=copy, correction=None)
        submit(reviewer, "review", article=article, draft_seq=draft, approve=True)
        published = submit(writer, "publish", article=article, draft_seq=draft, repeat=i == 0)
        story.append([outlet, article, published])
    shell.reload()
    front = shell.show(7)
    assert shell.s == front
    article = story[0][1]
    edit = submit(who[0], "edit", article=article, title="Срок поставок уточняется",
                  copy="Дату пока не подтвердили.", correction="Прогноз не был обещанием.")
    submit(who[4], "review", article=article, draft_seq=edit, approve=True)
    shell.reload()
    submit(who[0], "publish", article=article, draft_seq=edit, deny="busy")
    advance(target / "aiworld", db, 1, metrics)
    shell.reload()
    assert shell.s["groups"][0]["articles"] == front["groups"][0]["articles"]
    publish = submit(who[0], "publish", article=article, draft_seq=edit, repeat=True)
    corrected = shell.show(7)
    assert corrected == shell.show(7)
    submit(hero, "withdraw", article=story[1][1])
    submit(who[2], "close", outlet=story[2][0])
    removed = shell.show(7)
    assert removed == shell.show(7)
    advance(target / "aiworld", db, 7, metrics)
    quiet = shell.show(7)
    assert quiet == shell.show(7)
    archive = shell.show()
    assert archive["groups"][:2] == removed["groups"][:2]
    trace = dict(actors=actors, story=story, correction=publish, front=front, corrected=corrected,
                 removed=removed, quiet=quiet, work=measure(target, db)["work"])
    return trace


def trial(seed, base, target, tmp, out):
    old, ambient = tmp / "old.db", tmp / "quiet.db"
    cmd(base, "new", "--db", old, "--residents", 16, "--seed", seed)
    backup(old, ambient)
    advance(base, ambient, 7)
    rows = events(ambient)
    negative = dict(events=len(rows), openings=len(facts(rows)),
                    press=sum(r[2] == "press_v1" for r in rows))
    actors = json.loads(cmd(target / "examples/press111_seed", old))
    pristine = journal_hash(events(old))
    results = {}
    for arm in ("BASE", "AA", "OFF", "ON", "REPEAT"):
        db = tmp / f"{arm}.db"
        backup(old, db)
        assert journal_hash(events(db)) == pristine
        stats = dict(elapsed_ms=0, peak_kib=0)
        if arm in ("ON", "REPEAT"):
            start = time.perf_counter()
            trace = scheduled(db, target, actors, stats)
            stats["diagnostics_ms"] = round(1000 * (time.perf_counter()-start)-stats["elapsed_ms"], 2)
            rows = events(db)
            trace["records"] = [r for r in rows if r[2] == "press_v1" or r[0] in (18,19)]
            trace["seed"] = seed
            audit(trace)
            if arm == "ON":
                (out / f"{seed}.json").write_text(json.dumps(trace, ensure_ascii=False, indent=1)+"\n")
                contrast = compare(trace["front"])
        else:
            binary = base if arm != "OFF" else target / "aiworld"
            for days in (1,7):
                advance(binary, db, days, stats)
            rows = events(db)
            assert all(r[2] != "press_v1" for r in rows)
        summary = measure(target, db)
        results[arm] = effects(rows, actors["staff"][:4], summary, stats)
        assert summary == measure(target, db)
    assert journal_hash(events(old)) == pristine
    for key in ("journal", "digest"):
        assert results["BASE"][key] == results["AA"][key] == results["OFF"][key]
    assert results["ON"]["journal"] == results["REPEAT"]["journal"]
    return dict(seed=seed, ambient=negative, start=pristine, alternatives=contrast,
                quiet_openings=len(trace["quiet"]["groups"]), **results)


def main():
    if not __debug__:
        raise SystemExit("do not use -O")
    p = argparse.ArgumentParser()
    p.add_argument("--base", required=True, type=Path)
    p.add_argument("--target", required=True, type=Path, help="candidate debug directory")
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("seeds", type=int, nargs="+")
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=False)
    with (a.out / "runs.jsonl").open("w") as log:
        for seed in a.seeds:
            with tempfile.TemporaryDirectory() as tmp:
                r = trial(seed, a.base.resolve(), a.target.resolve(), Path(tmp), a.out)
                print(json.dumps(r), file=log, flush=True)
                print(seed, r["alternatives"], r["quiet_openings"], r["ON"]["press_min"], flush=True)


if __name__ == "__main__":
    main()
