"""Compare closed scratch saves from the #92 replay protocol; never open a player save."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path


def read(file, query):
    if not file.is_file() or Path(f"{file}-wal").exists():
        raise ValueError(f"need a closed complete database: {file}")
    with closing(sqlite3.connect(f"{file.resolve().as_uri()}?mode=ro&immutable=1", uri=True)) as c:
        return list(c.execute(query))


def equal(actual, expected, label):
    if actual != expected:
        raise ValueError(f"check failed: {label}")


def compare(root, seed):
    rows = "SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"
    meta = "SELECT key,value FROM meta ORDER BY key"
    source = root / f"base-{seed}" / "a.db"
    before = read(source, rows)
    if not before or json.loads(before[0][-1])["seed"] != seed:
        raise ValueError(f"empty or wrong world {seed}")
    for label in ("base", "new"):
        for sample in ("a.db", "repeat.db"):
            path = root / f"{label}-{seed}" / sample
            equal(read(path, rows), before, f"OFF journal {path}")
            equal(read(path, meta), read(source, meta), f"OFF meta {path}")

    runs = root / f"held-{seed}"
    equal(read(runs / "a.db", rows), read(runs / "repeat.db", rows), "continued controls")
    continued = read(runs / "b.db", rows)
    equal(continued[:len(before)], before, "prefix unchanged")
    changes = [r for r in continued if r[2] == "registry"]
    verbs = [json.loads(r[-1])["record"]["request"]["action"]["kind"] for r in changes]
    equal(verbs, ["publish_work", "publish_work", "create_site", "create_site",
                  "bind_domain", "editor", "rename", "offer", "withdraw", "offer",
                  "buy", "close"], "registry actions")
    equal([r[0] for r in changes], list(range(len(before) + 1, len(before) + 13)), "seq")
    equal({r[1] for r in changes}, {288000}, "clock")
    equal({r[3] for r in changes}, {None}, "no public subject")
    price = json.loads(changes[-2][-1])["record"]["request"]["action"]["payload"]["amount_minor"]
    equal(price, 12345, "price")
    return len(before)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("seeds", type=int, nargs="+")
    args = parser.parse_args()
    if len(set(args.seeds)) != len(args.seeds):
        parser.error("duplicate seeds")
    total = sum(compare(args.path, seed) for seed in args.seeds)
    print(f"matched {len(args.seeds)} worlds, {total} original events per arm")
