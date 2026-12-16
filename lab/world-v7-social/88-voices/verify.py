"""Rebuild disposable worlds; read canonical records, not UI counters."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory


def run(program, *args):
    return subprocess.check_output([program, *map(str, args)], encoding="utf-8",
                                   env={k: v for k, v in os.environ.items() if k != "AIWORLD_SOCIAL"})


def snapshot(path):
    h = hashlib.sha256()
    with closing(sqlite3.connect(path)) as db:
        for sql in ["SELECT * FROM events ORDER BY seq", "SELECT * FROM meta ORDER BY key",
                    "SELECT * FROM llm_calls ORDER BY key"]:
            for row in db.execute(sql):
                h.update(json.dumps(row, separators=(",", ":")).encode() + b"\n")
        return h.hexdigest(), db.execute("SELECT count(*) FROM events").fetchone()[0]


def tamper(game, path, seq):
    with closing(sqlite3.connect(path)) as db:
        original, = db.execute("SELECT payload FROM events WHERE seq=?", (seq,)).fetchone()
        for what in ["text", "minutes", "target"]:
            forged = json.loads(original)
            act, = forged["actions"]
            request = act["reaction83"]["request"]
            assert request["request_id"].startswith("game88:")
            if what == "text":
                request["payload"]["text"] = "Посторонняя реплика"
            elif what == "minutes":
                act["minutes"] = 0
            else:
                request["target_id"] = 999
            db.execute("UPDATE events SET payload=? WHERE seq=?", (json.dumps(forged), seq))
            db.commit()
            result = subprocess.run([game, path, "validate"], text=True, capture_output=True)
            assert result.returncode and "invalid " in result.stderr, result
        db.execute("UPDATE events SET payload=? WHERE seq=?", (original, seq))
        db.commit()
    run(game, path, "validate")


def main():
    ap = argparse.ArgumentParser()
    for flag in ("stock", "patched", "game"):
        ap.add_argument("--" + flag, required=True)
    ap.add_argument("--holdout", action="store_true")
    args = ap.parse_args()
    assert Path(args.stock).read_bytes() != Path(args.patched).read_bytes(), "separate build trees required"
    start = 88711 if args.holdout else 88011
    with TemporaryDirectory(prefix="v88-contract-") as t:
        print(run(args.game, Path(t) / "auth.db", "contract", start).strip())
    checked = False
    for i in range(8):
        case = (i + (4 if args.holdout else 0)) % 8
        seed = start + i
        row = {"seed": seed, "case": case}
        with TemporaryDirectory(prefix="v88-") as t:
            t = Path(t)
            old = t / "old.db"
            run(args.stock, old, seed, 30, 14)
            row["off"], row["legacy_events"] = snapshot(old)
            with closing(sqlite3.connect(old)) as db:
                stock_posts = [(a["minutes"], d["text"], d["comments"])
                               for p, in db.execute("SELECT payload FROM events WHERE kind='action_resolved'")
                               for a in json.loads(p)["actions"] if a["ok"]
                               for _, d in a["effects"] if d["type"] == "post"]
            row["stock"] = {
                "posts": len(stock_posts),
                "repeats": len(stock_posts) - len({text for _, text, _ in stock_posts}),
                "estimated_comments": sum(n for _, _, n in stock_posts),
                "post_minutes": sum(m for m, _, _ in stock_posts),
            }
            run(args.game, old, "validate")
            assert snapshot(old)[0] == row["off"]
            vanilla = t / "off.db"
            run(args.patched, vanilla, seed, 30, 14)
            assert snapshot(vanilla)[0] == row["off"]
            for mode in ["quiet", "likes", "voices", "split"]:
                path = t / f"{mode}.db"
                result = json.loads(run(args.game, path, mode, seed, case))
                result["journal"], result["events"] = snapshot(path)
                assert len(result["automatic"]) * 15 == result["minutes"]
                assert result["revision"] == result["events"]
                if mode == "split":
                    assert result == {**row["voices"], "mode": "split"}, result
                    row["split_identical"] = True
                else:
                    row[mode] = result
                if mode == "voices" and result["automatic"] and not checked:
                    tamper(args.game, path, result["automatic"][0]["seq"])
                    assert snapshot(path)[0] == result["journal"]
                    row["tamper_rejected"] = ["text", "minutes", "target"]
                    checked = True
            if case in (3, 7):
                assert row["quiet"]["journal"] == row["voices"]["journal"]
            print(json.dumps(row, ensure_ascii=False, sort_keys=True), flush=True)
    assert checked


if __name__ == "__main__":
    main()
