"""Create disposable stock worlds, reopen with report and compare full journals."""
import argparse
import collections
import hashlib
import json
import os
import sqlite3
import subprocess
import tempfile
from pathlib import Path


def digest(db):
    with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as conn:
        rows = conn.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq").fetchall()
    sha = hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()
    posts = [a for _, _, k, _, p in rows if k == 'action_resolved'
             for a in json.loads(p)['actions'] if a['ok'] and a['primitive']['kind'] == 'post']
    return dict(events=len(rows), sha256=sha, posts=len(posts),
                minutes=sum(a['minutes'] for a in posts),
                histogram=dict(sorted(collections.Counter(a['minutes'] for a in posts).items())))


def trial(cli, seed, folder):
    db = folder / f"game-{seed}.db"
    env = os.environ.copy()
    env.pop("AIWORLD_SOCIAL", None)

    def run(command, *args):
        subprocess.run([cli, command, "--db", db, *args], check=True, env=env,
                       stdout=subprocess.DEVNULL)
    run('new', '--residents', '60', '--seed', str(seed))
    run('run', '--days', '30', '--mind', 'mock')
    first = digest(db)
    run('report')
    assert digest(db) == first
    return dict(seed=seed, **first)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cli", type=Path)
    ap.add_argument("--held", action="store_true")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        print(json.dumps([trial(args.cli, seed, Path(folder)) for seed in
                          ([84071, 84072, 84073] if args.held else [84001])], indent=2))
