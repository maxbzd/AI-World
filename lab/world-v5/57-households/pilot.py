"""Reproduce a vanilla R6 control without using a player's database."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[3]


def inspect(db):
    con = sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)
    try:
        rows = list(con.execute("select seq,t,payload from events order by seq"))
    finally:
        con.close()
    counts = collections.Counter()
    for _, _, data in rows:
        event = json.loads(data)
        if event['type'] == 'reflected':
            counts['thought'] += 1
        for a in event.get('actions', []):
            counts['success' if a['ok'] else 'refused'] += 1
            if a['ok'] and a['primitive']['kind'] == 'leisure':
                counts[a['primitive']['activity']] += 1
    return dict(events=len(rows), counts=counts,
                sha256=hashlib.sha256(json.dumps(rows).encode()).hexdigest())


def run(cli):
    with tempfile.TemporaryDirectory(prefix="aiw57-") as temp:
        runs = []
        for db in (Path(temp) / 'a.db', Path(temp) / 'aa.db'):
            for args in (['new', '--seed', '57000', '--residents', '8'],
                         ['run', '--mind', 'mock', '--parallel', '0', '--days', '60']):
                subprocess.run([cli, *args, '--db', db], cwd=ROOT, check=True,
                               stdout=subprocess.DEVNULL)
            runs.append(inspect(db))
        if runs[0] != runs[1]:
            raise RuntimeError('A/A did not replay')
        print(json.dumps(runs[0], sort_keys=True, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('cli', type=Path)
    run(parser.parse_args().cli.resolve())
