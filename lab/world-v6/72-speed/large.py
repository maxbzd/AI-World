"""Lab-only: open and continue a 3,000-person non-Studio fixture, never change the cap."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import time

from matrix import ROOT, VARIANTS, check, elapsed, journal, limits, session
from measure import available, db_size


def trial(folder, v, n):
    with TemporaryDirectory(prefix='large72-') as tmp:
        data = Path(tmp).resolve()
        check(available() >= 1024 and shutil.disk_usage(data).free >= 640 << 20, 'no spare capacity')
        path = data / 'worlds' / 'lab72'
        path.mkdir(parents=True)
        db = path / 'world.db'
        env = {k: val for k, val in os.environ.items() if not k.upper().startswith('AIWORLD_')}
        subprocess.run([folder / 'aiworld', 'new', '--db', db, '--residents', str(n), '--seed', '72300'],
                       cwd=ROOT, env=env, preexec_fn=limits, timeout=120, check=True,
                       stdout=subprocess.DEVNULL)
        (path / 'meta.json').write_text(json.dumps(dict(id='lab72', name='Lab 72', seed=72300,
                                                        created=1, residents=n)))
        with session(folder / v, data) as (call, _):
            check(call('/app/api/worlds')['max_founders'] == 1000, 'unexpected cap')
            call('/app/api/worlds', dict(studio=True, residents=3000), reject=b'1000')
            call('/app/api/worlds/lab72/open', {})
            check(len(call('/api/world')['residents']) == n, 'wrong population')
            t = time.perf_counter_ns()
            call('/api/run', {'days': 2})
            latency = elapsed(t)
            world = call('/api/world')
            check(world['now_minutes'] == 2880, 'wrong clock')
            rss = call.peak_rss()
        check(db_size(db) <= 512 << 20, 'disk budget')
        proof = journal(db)
        with session(folder / v, data) as (call, _):
            call('/app/api/worlds/lab72/open', {})
            check(world == call('/api/world'), 'restart mismatch')
        check(journal(db) == proof, 'restart changed history')
        return dict(variant=v, n=n, seed=72300, days=2, two_days_us=latency, rss_kib=rss,
                    db_bytes=db_size(db), proof=dict(digest=world['digest'], **proof))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('folder', type=Path)
    folder = parser.parse_args().folder.resolve()
    pilot = trial(folder, 'A', 1000)
    print(json.dumps(pilot), flush=True)
    check(6*pilot['rss_kib']/1024 < min(1200, available()-256) and 6*pilot['db_bytes'] < 384 << 20,
          'pilot too large')
    reference = None
    for v in VARIANTS:
        row = trial(folder, v, 3000)
        if reference is not None:
            check(row['proof'] == reference, 'variant mismatch')
        reference = row['proof']
        print(json.dumps(row), flush=True)
