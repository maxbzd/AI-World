#!/usr/bin/env python3
"""Post-demo CLI boundary tests. Run only on the synthetic owner.py example."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

from verify import rows, run


def main():
    bin_dir, db = (Path(s).resolve() for s in sys.argv[1:])
    before = rows(db)
    events = before[1]
    assert len(events) == 45 and json.loads(events[0][4])["seed"] == 11901
    last = json.loads(events[-1][4])["record"]["request"]
    assert last["payload"] == {"kind": "moderate", "thread": 35, "status": "closed"}
    cli = bin_dir / "aiworld-forums"
    world = json.loads(run(cli, db))["world_id"]
    assert world == last["world_id"]
    who = ["--resident", str(last["actor"])]
    flags = ["--stdin", "--intervene", *who]

    def no(*args, data):
        assert not run(cli, db, *args, payload=data, fail=True)
        assert rows(db) == before

    no("--stdin", data=last)
    no("--stdin", "--intervene", data=last)
    no(*flags, data=dict(last, score=1))
    no(*flags, data=dict(last, request_id="q" * 32769))
    no("--stdin", *who, data=dict(world_id=world, query=dict(
        kind="open", thread=35, order="top", archive=True)))
    no("--stdin", "--resident", "8", data=dict(world_id=world, query=dict(kind="mine", reply=37)))

    replay = json.loads(run(cli, db, *flags, payload=last))
    assert replay["accepted"] and replay["replayed"] and replay["event_ids"] == [45]
    assert replay["amount_minor"] == 0 and replay["cost_minutes"] == 2
    with TemporaryDirectory() as temp:
        child = Path(temp) / "copy.db"
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(child)) as target:
                source.backup(target)
        assert json.loads(run(cli, child))["world_id"] != world
        answer = json.loads(run(cli, child, *flags, payload=last))
        assert not answer["accepted"] and not answer["event_ids"] and answer["reason"] == "unavailable"
        assert rows(child) == before
    assert rows(db) == before
    print("6 denied reads/writes, 1 exact retry, 1 cross-copy request rejected; originals unchanged")


if __name__ == "__main__":
    main()
