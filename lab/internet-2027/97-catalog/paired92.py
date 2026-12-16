"""Inspect copies of the three independent №92 baseline worlds, no source writes."""
from pathlib import Path
from contextlib import closing
import json
import sqlite3
import sys
import tempfile

from replay import check, inspect, snapshot

candidate, *sources = map(lambda s: Path(s).resolve(), sys.argv[1:])
check(len(sources) == 3, "supply 92001, 92002, 92003 a.db")
for source, seed, owners in zip(sources, range(92001, 92004), [[1, 3], [1, 4], [1, 2]]):
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "copy.db"
        with (closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src,
              closing(sqlite3.connect(db)) as dst):
            src.backup(dst)
            header = json.loads(dst.execute("SELECT payload FROM events WHERE seq=1").fetchone()[0])
            check(header["seed"] == seed, "unexpected seed")
            starts = []
            for seq, payload in dst.execute(
                "SELECT seq, payload FROM events WHERE kind='action_resolved' AND t=0 ORDER BY seq"
            ):
                for action in json.loads(payload)["actions"]:
                    for owner, effect in action["effects"]:
                        if effect["type"] == "start_work" and effect["work"]["kind"] == "app":
                            w = effect["work"]
                            check(w["title"] == "Мастерская" and w["id"] == 1, "wrong work")
                            starts.append((seq, owner, w["id"]))
            check([row[1] for row in starts] == owners, starts)
        before = snapshot(db)
        report = inspect(candidate, db, "paired-" + str(seed))
        check(report["shelf"]["mode"] == "off", "old file was opted in")
        check(report["works"]["published_not_necessarily_live"] == 2, "title collision")
        check(not report["shelf"]["apps"], "unexpected launchable app")
        check(before == snapshot(db), "changed copy")
        print(json.dumps(dict(seed=seed, starts=starts, journal_sha=before["journal_sha"],
                              published=2, apps=0)))
