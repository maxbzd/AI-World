"""Negative owner-CLI boundary tests on disposable SQLite files, not a performance run."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from run import cmd, backup, events, journal_hash, ENV


def check(base, target, d):
    a, b = d / "a.db", d / "b.db"
    cmd(base, "new", "--db", a, "--seed", 111001, "--residents", 16)
    backup(a, b)
    before = journal_hash(events(a))
    assert journal_hash(events(b)) == before
    exe = target / "aiworld-press"

    def show(db):
        return json.loads(cmd(exe, "--db", db, "show", enabled=True))

    one, two = show(a), show(b)
    assert one["world_id"] != two["world_id"] and dict(one, world_id=two["world_id"]) == two
    req = dict(actor=1, expected_revision=one["revision"], expected_minute=one["now_minutes"],
               request_id="open-1", world_id=one["world_id"],
               action=dict(kind="open", reviewer=2, name="Вестник двора"))
    n = 0
    for db, who, confirmed, enabled, data in [
        (b, 1, True, True, req), (a, 2, True, True, req),
        (a, None, True, True, req), (a, 1, False, True, req),
        (a, 1, True, False, req), (a, 1, True, True, dict(req, fake=True)),
        (a, 1, True, True, dict(req, request_id="X"*16385)),
        (a, 1, True, True, dict(req, expected_minute=999)),
    ]:
        args = [exe, "--db", db] + (["--god-as", who] if who else []) + ["send"]
        if confirmed:
            args.append("--confirm")
        r = json.loads(cmd(*args, enabled=enabled, body=data, error=True))
        assert r["accepted"] is False and journal_hash(events(db)) == before
        n += 1
    args = [exe, "--db", a, "--god-as", 1, "send", "--confirm"]
    ok = json.loads(cmd(*args, enabled=True, body=req))
    after = journal_hash(events(a))
    assert ok["accepted"] and ok["reason"] == "applied" and ok["event_refs"] == [18]
    assert after != before and journal_hash(events(b)) == before
    assert json.loads(cmd(*args, enabled=True, body=req)) == dict(ok, reason="replayed")
    assert journal_hash(events(a)) == after
    # The old binary must not silently drop the unknown event on rollback.
    result = subprocess.run([base,"run","--db",a,"--days","1","--mind","mock","--parallel","0"],
                            env=ENV, capture_output=True)
    assert result.returncode and b"press_v1" in result.stderr and journal_hash(events(a)) == after
    assert show(a)["revision"] == 18 and show(b) == two
    print(json.dumps(dict(seed=111001, equal_copies_before=True, refused_without_change=n,
                          ok_seq=18, replay_seq=18, old_reader_rejected_without_loss=True,
                          other_copy_unchanged=True)))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("do not use -O")
    p = argparse.ArgumentParser()
    p.add_argument("--base", required=True, type=Path)
    p.add_argument("--target", required=True, type=Path)
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check(a.base.resolve(), a.target.resolve(), Path(tmp))
