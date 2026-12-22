"""Real desktop import from a pinned older binary, two continuations, negative copies."""
from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
import sys
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lab" / "fork_lab"))
from desktop import desktop


def log(db):
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as c:
        return [tuple(row) for row in c.execute("select seq,t,kind,subject,payload from events order by seq")]


def state(app):
    world = app.call("/api/world")
    return world["now_minutes"], world["digest"], len(world["residents"])


def test(exe, baseline):
    errors = []
    with desktop(baseline) as old:
        key = old.create(31)
        old.call("/api/run", {"days": 45})
        before = state(old)
        old.call("/app/api/world/close", {})
        old_sha = old.fingerprint(key)
        left = old.call(f"/app/api/worlds/{key}/duplicate", {"reseed": False})["id"]
        old.call(f"/app/api/worlds/{left}/open", {})
        old.call("/api/run", {"days": 45})
        expected = state(old)
        old.call("/app/api/world/close", {})
        expected_log = log(old.db(left))
        with desktop(exe) as new:
            import shutil
            shutil.copytree(old.db(key).parent, new.db(key).parent)
            start = f"/app/api/worlds/{key}/open"
            new.call(start, {})
            assert state(new) == before
            new.call("/api/run", {"days": 45})
            assert state(new) == expected
            for _ in range(2):
                new.call("/app/api/world/close", {})
                new.call(start, {})
                assert state(new) == expected
            full = new.create(31)
            new.call("/api/run", {"days": 90})
            assert state(new) == expected
            new.call("/app/api/world/close", {})
            for other in (key, full):
                rows = log(new.db(other))
                assert rows == expected_log, next(
                    (f"first difference seq {a[0]}" for a, b in zip(rows, expected_log) if a != b),
                    f"unequal lengths {len(rows)}/{len(expected_log)}")
            print("seed 31; base 45+45 = copy across versions = clean 90, two reloads:",
                  expected, len(expected_log), hashlib.sha256(repr(expected_log).encode()).hexdigest())
            for problem, sql in [
                ("empty", "delete from events"),
                ("gap", "delete from events where seq=2"),
                ("lost-clock", "delete from meta where key='now'"),
                ("rewind", "update meta set value='0' where key='now'"),
                ("bad-clock", "update meta set value='no' where key='now'"),
                ("bad-tail", "update events set payload='{' where seq=(select max(seq) from events)"),
            ]:
                copy = new.call(f"/app/api/worlds/{key}/duplicate", {"reseed": False})["id"]
                with closing(sqlite3.connect(new.db(copy))) as c:
                    assert c.execute(sql).rowcount > 0
                    c.commit()
                fingerprint = new.fingerprint(copy)
                try:
                    new.call(f"/app/api/worlds/{copy}/open", {})
                except HTTPError as e:
                    assert e.code in (400, 409), e
                else:
                    errors.append(problem)
                    new.call("/app/api/world/close", {})
                assert new.fingerprint(copy) == fingerprint
            assert old.fingerprint(key) == old_sha
            print("Accepted damaged copies (expected none):", errors)
            assert not errors, errors


if __name__ == "__main__":
    test(*sys.argv[1:])
