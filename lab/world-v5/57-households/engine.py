"""Wire protocol, read-only observation, and time accounting for an R6 trial."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[3]
DAY = 1440
END = DAY * 60
MINUTES = {"invite": 10, "chores": 75, "practice": 90, "walk": 60}


def require(test, message):
    if not test:
        raise ValueError(message)


def length(choice):
    if choice["activity"] == "message":
        return min(25, 3 + len(choice["text"]) // 30)
    return MINUTES[choice["activity"]]


def calendar(effects):
    return [(who, fx["record"]) for who, fx in effects if fx["type"] == "life"
            and fx["record"]["change"] == "calendar"]


def activity(action):
    p = action["primitive"]
    return p["activity"] if p["kind"] in ("leisure", "spend_time") else p["kind"]


class Log:
    """Read from the actual SQLite journal; never treat a planner entry as a success."""
    def __init__(self):
        self.by_seq = {}
        self.sha = hashlib.sha256()
        self.slots = defaultdict(list)
        self.native_chores = {}

    def read(self, db):
        rows = db.execute("SELECT seq,t,payload FROM events WHERE seq>? ORDER BY seq",
                          (next(reversed(self.by_seq), 0),))
        for seq, at, payload in rows:
            self.sha.update(json.dumps([seq, at, payload]).encode() + b"\n")
            self.add(seq, at, json.loads(payload))

    def add(self, seq, at, event):
        require(seq not in self.by_seq, "duplicate event")
        self.by_seq[seq] = at, event
        if event["type"] == "action_resolved":
            who = event["id"]
            for action in event["actions"]:
                if not action["ok"]:
                    continue
                kind = activity(action)
                if kind == "chores" and not event["intent"].startswith("57/"):
                    self.native_chores[(at // DAY, who)] = seq
                self.reserve(who, at, action["minutes"], seq)
                at += action["minutes"]
        elif event.get("cause") == "Встреча":
            for who, record in calendar(event["effects"]):
                if record["attended"]:
                    self.reserve(who, at, 90, seq)

    def reserve(self, who, at, minutes, seq):
        end = at + minutes
        while at < end:
            day = at // DAY
            until = min(end, (day + 1) * DAY)
            self.slots[day, who].append((at, until, seq))
            at = until

    def used(self, day, who):
        return sum(b - a for a, b, _ in self.slots[day, who])

    def busy(self, who, at, minutes, exclude=None):
        return any(s != exclude and a < at + minutes and b > at
                   for a, b, s in self.slots[at // DAY, who])


def receipt(event, who, intent, choice):
    require(event["type"] == "action_resolved" and event["id"] == who
            and event["intent"] == intent and len(event["actions"]) == 1, "wrong event")
    action = event["actions"][0]
    kind = choice["activity"]
    p = action["primitive"]
    require(activity(action) == kind, "wrong activity")
    require(not any(f["type"] == "cash" for _, f in action["effects"]), "unexpected money")
    if not action["ok"]:
        require(not action["effects"] and not action["minutes"], "side effect of rejection")
        return False
    require(action["minutes"] == length(choice), "unexpected duration")
    if kind == "message":
        target = {"type": "message", "to": choice["who"], "text": choice["text"]}
        require(p["to"] == choice["who"] and p["text"] == choice["text"]
                and [who, target] in action["effects"], "message not delivered")
    else:
        require(p["kind"] == "leisure" and all(p[k] == v for k, v in choice.items()),
                "different leisure choice")
        if kind == "invite":
            parties = {who, choice["who"]}
            rows = calendar(action["effects"])
            require(len(rows) == 2 and all({i, r["other"]} == parties for i, r in rows)
                    and {i for i, _ in rows} == parties and rows[0][1]["booking"]
                    == rows[1][1]["booking"], "invitation mismatch")
        else:
            entries = [f["record"]["entry"] for i, f in action["effects"]
                       if i == who and f["type"] == "life" and f["record"]["change"] == "session"]
            require(len(entries) == 1 and entries[0]["activity"] == kind
                    and entries[0]["minutes"] == length(choice), "missing session")
    return True


class World:
    """One unshared local process, one temporary DB; latest snapshot keyed by ID."""
    def __init__(self, binary, seed):
        self.binary = Path(binary).resolve()
        self.seed = seed
        self.log = Log()
        self.at = 0
        self.commands = {}

    def __enter__(self):
        self.tmp = TemporaryDirectory(prefix="aiw57-")
        db = Path(self.tmp.name).resolve() / "trial.db"
        self.proc = subprocess.Popen([self.binary, db, str(self.seed)], cwd=ROOT,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     text=True, encoding="utf8")
        try:
            self.people = self._snapshot(0)
            self.db = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)
            self.log.read(self.db)
        except BaseException:
            self.__exit__(True, None, None)
            raise
        return self

    def __exit__(self, failed, *_):
        if hasattr(self, "db"):
            self.db.close()
        self.proc.stdin.close()
        self.proc.stdout.close()
        code = self.proc.wait()
        self.tmp.cleanup()
        if not failed:
            require(not code, f"adapter failed: {code}")

    def send(self, op, **args):
        print(json.dumps(dict(op=op, **args)), file=self.proc.stdin, flush=True)
        result = self.proc.stdout.readline()
        require(result, f"R6 stopped: seed={self.seed}, op={op}, t={self.at}")
        return json.loads(result)

    def _snapshot(self, at):
        return {int(i): p for i, p in self.send("advance", at=at).items()}

    def advance(self, at):
        self.at = at
        self.people = self._snapshot(at)
        self.log.read(self.db)

    def play(self, actor, intent, **choice):
        require(intent not in self.commands, "duplicate submission")
        action = self.send("play", id=actor, intent=intent, choice=choice)
        self.log.read(self.db)
        seq = next(reversed(self.log.by_seq))
        at, event = self.log.by_seq[seq]
        require(self.at == at and event["actions"] == [action], "journal/adapter mismatch")
        ok = receipt(event, actor, intent, choice)
        self.commands[intent] = seq, actor, choice
        # Refresh also the other person's wake time and calendar between actions.
        self.people = self._snapshot(at)
        return seq, ok
