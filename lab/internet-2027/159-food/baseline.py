"""Run from repo root. Old, independent AI World binary only; no player saves."""
import hashlib
import json
import pathlib
import sqlite3
import subprocess
import sys
import tempfile


def run(binary, seed, out):
    subprocess.run([binary, 'new', '--db', out, '--seed', str(seed), '--residents', '16'],
                   check=True, stdout=subprocess.DEVNULL)
    subprocess.run([binary, 'run', '--db', out, '--days', '7', '--mind', 'mock'],
                   check=True, stdout=subprocess.DEVNULL)
    with sqlite3.connect(out) as db:
        data = list(db.execute('select * from events order by seq'))
        return dict(seed=seed, events=len(data), actions=sum(row[2] == 'action_resolved' for row in data),
                    orders=sum(row[2] == 'food_v1' for row in data),
                    sha256=hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest())


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        for pilot in (159001, 159002):
            print(json.dumps(run(sys.argv[1], pilot, pathlib.Path(tmp) / str(pilot))))
