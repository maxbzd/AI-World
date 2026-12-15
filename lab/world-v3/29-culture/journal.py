"""Read an artificial projection of Store::append; never open a player's database."""
import json
import sqlite3
from contextlib import closing

TABLE = """CREATE TABLE events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    t INTEGER NOT NULL,
    kind TEXT NOT NULL,
    subject INTEGER,
    payload TEXT NOT NULL);"""


def leisure(session):
    """Candidate Primitive::Leisure for inspection only, not an executed game event."""
    return {"kind": "leisure", "activity": session.form, "subject": session.subject,
            "who": 0, "text": ""}


def fixture():
    """Hand-built, valid field shapes; nonessential effects omitted. Times in minutes."""
    post = {"type": "post", "id": 47, "text": "Рисунок", "topic": "drawing",
            "likes": 5000, "comments": 300, "new_followers": 270}
    publish = {"primitive": {"kind": "post", "text": post["text"], "topic": post["topic"]},
               "ok": True, "minutes": 15, "price": None, "note": "", "effects": [[1, post]]}
    yield 60, {"type": "action_resolved", "id": 1, "intent": "", "actions": [publish]}
    yield 90, {"type": "group_monthly", "group": 5, "pairs": [[1, 2], [1, 2]]}
    calendar = []
    for actor, other in [(1, 9), (9, 1)]:
        meet = {"change": "calendar", "booking": None, "other": other, "note": "",
                "attended": True, "failed": False}
        calendar.append([actor, {"type": "life", "record": meet}])
    yield 240, {"type": "effects", "id": 1, "cause": "Встреча", "effects": calendar}
    entry = {"at": 10080, "activity": "practice", "subject": "drawing", "note": "",
             "minutes": 90, "change": 0.04}
    skill = {"theory": 0., "practice": 0.04, "error": 0., "minutes": 90, "attempts": 1,
             "at": 10080, "cases": 0, "source": 0, "part": 0, "last_format": "practice",
             "last_title": ""}
    record = {"change": "session", "entry": entry, "skill": skill, "strain": 3.9, "social": 0.}
    choice = {"kind": "leisure", "activity": "practice", "subject": "drawing", "who": 0,
              "text": ""}
    action = {"primitive": choice, "ok": True, "minutes": 90, "price": None, "note": "",
              "effects": [[9, {"type": "life", "record": record}]]}
    yield 10080, {"type": "action_resolved", "id": 9, "intent": "", "actions": [action]}


def project(rows, through):
    """Evidence types stay separate. No inference from prose or from pair proximity."""
    meetings, pairs, work, news = set(), set(), set(), set()
    by_seq = {}
    for seq, t, kind, actor, raw in rows:
        if t > through:
            continue
        if seq in by_seq:
            if by_seq[seq] != (t, kind, actor, raw):
                raise ValueError("conflicting copies of a journal row")
            continue
        by_seq[seq] = t, kind, actor, raw
        payload = json.loads(raw)
        if kind != payload["type"] or actor != payload.get("id"):
            raise ValueError("payload does not match row")
        if kind == "effects":
            attended = set()
            for who, delta in payload["effects"]:
                if delta["type"] != "life":
                    continue
                r = delta["record"]
                if (r["change"] == "calendar" and r["attended"] is True
                        and r["failed"] is False and r["booking"] is None):
                    attended.add((who, r["other"]))
            meetings.update((seq, a, b) for a, b in attended if a < b and (b, a) in attended)
        elif kind == "group_monthly":
            pairs.update((seq, min(a, b), max(a, b)) for a, b in payload["pairs"] if a != b)
        elif kind == "action_resolved":
            for index, action in enumerate(payload["actions"]):
                if action["ok"] is not True:
                    continue
                for who, delta in action["effects"]:
                    if delta["type"] == "post" and (delta["likes"] >= 100
                                                     or delta["new_followers"] >= 50):
                        news.add((seq, who, delta["id"], delta["likes"]))
                    if delta["type"] == "life" and delta["record"]["change"] == "session":
                        entry = delta["record"]["entry"]
                        if entry["at"] == t and entry["minutes"] > 0:
                            work.add((seq, index, who, entry["subject"], entry["activity"],
                                      entry["minutes"]))
    return {"attended": sorted(meetings), "group_pairs": sorted(pairs),
            "sessions": sorted(work), "public_posts": sorted(news)}


def demo(through=10080, events=None):
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute(TABLE)
        for t, payload in fixture() if events is None else events:
            db.execute("INSERT INTO events(t,kind,subject,payload) VALUES (?,?,?,?)",
                       (t, payload["type"], payload.get("id"), json.dumps(payload)))
        db.commit()
        db.execute("PRAGMA query_only = ON")
        return project(db.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"),
                       through)


if __name__ == "__main__":
    print(json.dumps(demo(), indent=2))
