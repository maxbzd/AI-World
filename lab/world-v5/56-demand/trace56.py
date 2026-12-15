"""Run only isolated, newly created, offline worlds. Python 3.10+."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[3]
PACK_HASH = 0x72B2483360F80273
PILOT = 560000
SEEDS = tuple(range(560101, 560113))
DAYS = 364
PEOPLE = 16
END = DAYS * 1440


def require(ok, message):
    if not ok:
        raise ValueError(message)


@dataclass(frozen=True, order=True)
class Point:
    seq: int
    index: int
    minute: int

    def before(self, other):
        # Process order and clocks must agree. No retrospective joins on time.
        return ((self.seq, self.index) < (other.seq, other.index)
                and self.minute < other.minute)


@dataclass(frozen=True)
class Death:
    point: Point
    who: int


@dataclass
class Step:
    point: Point
    who: int
    action: dict

    @property
    def p(self):
        return self.action["primitive"]

    @property
    def effects(self):
        return self.action["effects"]

    @property
    def cash(self):
        return sorted((i, e["amount"]) for i, e in self.effects if e["type"] == "cash")


def crosscheck(db, steps):
    # Independent traversal in SQLite (JSON functions). Count even rejected
    # group members. Summing only net money would miss a second balanced pair.
    sql = db.execute("""
        WITH actions AS (
            SELECT a.value AS body
            FROM events, json_each(events.payload, '$.actions') AS a
            WHERE events.kind='action_resolved'
        )
        SELECT count(*), sum(json_extract(body,'$.minutes')),
          sum(CASE WHEN json_extract(body, '$.ok')
                    AND json_extract(body, '$.primitive.kind')='society'
                    AND json_extract(body, '$.primitive.op')='pay' THEN 1 ELSE 0 END),
          sum((SELECT coalesce(sum(abs(json_extract(e.value,'$[1].amount'))),0)
               FROM json_each(body,'$.effects') AS e
               WHERE json_extract(e.value,'$[1].type')='cash'))
        FROM actions""").fetchone()
    actions = [r for r in steps if isinstance(r, Step)]
    check = (len(actions), sum(x.action["minutes"] for x in actions),
             sum(x.action["ok"] and x.p["kind"] == "society" and x.p["op"] == "pay"
                 for x in actions),
             sum(abs(value) for x in actions for _, value in x.cash))
    require(check == sql, f"incomplete action journal: {check} vs SQL {sql}")


def read(path, seed):
    """Consume only a closed temp DB, including every primitive in every group."""
    digest, roster = hashlib.sha256(), hashlib.sha256()
    steps = []
    born = set()
    last = 0
    with closing_db(path) as db:
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "SQLite")
        require(db.execute("select count(*) from llm_calls").fetchone() == (0,), "calls")
        require(db.execute("select value from meta where key='now'").fetchone()
                == (str(END),), "horizon")
        for seq, t, kind, subject, payload in db.execute(
                "select seq,t,kind,subject,payload from events order by seq"):
            require(seq == last + 1, f"skipped event {last + 1}")
            last = seq
            event = json.loads(payload)
            require(kind == event["type"], f"type {seq}")
            digest.update(json.dumps([seq, t, kind, subject, payload],
                                     separators=(",", ":")).encode() + b"\n")
            if seq == 1:
                require(kind == "world_created" and event["seed"] == seed
                        and event["residents"] == PEOPLE and event["start"] == 0
                        and event["pack"] == "kyiv-2019"
                        and event["pack_hash"] == PACK_HASH, "inputs")
            if kind == "born" and t == 0:
                roster.update(payload.encode() + b"\n")
                born.add(event["id"])
            require(kind != "god", "intervention")
            if kind == "died":
                require(event["id"] == subject, f"deceased {seq}")
                steps.append(Death(Point(seq, 0, t), subject))
            if kind == "action_resolved":
                require(event["id"] == subject, f"actor {seq}")
                for index, action in enumerate(event["actions"]):
                    steps.append(Step(Point(seq, index, t), subject, action))
        crosscheck(db, steps)
    require(len(born) == PEOPLE and steps, "missing roster or actions")
    return dict(seed=seed, roster=roster.hexdigest(), events=last,
                primitives=sum(isinstance(s, Step) for s in steps), journal=digest.hexdigest()), steps


@contextmanager
def closing_db(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        yield db
    finally:
        db.close()


def play(exe: Path, seed: int):
    with tempfile.TemporaryDirectory(prefix="demand56-") as temp:
        path = Path(temp) / "generated.db"
        env = {"LANG": "C", "TZ": "UTC"}
        if "SYSTEMROOT" in os.environ:
            env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        for command in (["new", "--seed", str(seed), "--residents", str(PEOPLE)],
                        ["run", "--mind", "mock", "--parallel", "0", "--days", str(DAYS)],
                        ["report", "--sample", "0"]):
            subprocess.run([str(exe.resolve()), *command, "--db", str(path)],
                           env=env, cwd=ROOT, check=True,
                           stdout=subprocess.DEVNULL, timeout=180)
        return read(path, seed)


if __name__ == "__main__":
    import sys
    pilot, actions = play(Path(sys.argv[1]), PILOT)
    print(json.dumps(pilot))
    for step in actions:
        if isinstance(step, Step) and step.p["kind"] == "society" and step.p["op"] in {
                "offer", "counter", "deliver", "pay", "accept", "cancel", "revise"}:
            print(step.point, step.who, step.p["op"], step.cash, step.action["ok"])
