"""Linux peak RSS, complete CLI 'run' including reopening and SQLite writes.
Avoid active compiler jobs during measurement. Alternating order, no observer.
"""
import argparse
import os
import subprocess
import tempfile
from pathlib import Path
from time import perf_counter
from study import CLI, HERE, journal, digest, table

parser = argparse.ArgumentParser()
parser.add_argument('--output', type=Path, default=HERE / 'scale.csv')
args = parser.parse_args()
results = []
for n in [150, 1000]:
    for rep in range(3):
        for mode in (['OFF', 'C'] if rep % 2 == 0 else ['C', 'OFF']):
            with tempfile.TemporaryDirectory() as d:
                db = Path(d) / 'world.db'
                env = dict(os.environ, AIWORLD_SOCIAL=mode)
                subprocess.check_call([CLI, 'new', '--db', db, '--seed', '80401', '--residents', str(n)],
                                      env=env, stdout=subprocess.DEVNULL)
                then = perf_counter()
                child = subprocess.Popen([CLI, 'run', '--db', db, '--days', '14', '--parallel', '0'],
                                         env=env, stdout=subprocess.DEVNULL)
                _, status, usage = os.wait4(child.pid, 0)
                child.returncode = os.waitstatus_to_exitcode(status)
                elapsed = perf_counter() - then
                assert child.returncode == 0
                rows = journal(db)
                current = dict(n=n, mode=mode, rep=rep + 1, wall_s=round(elapsed, 5), rss_kib=usage.ru_maxrss,
                               events=len(rows), follows=sum('"follow_origin"' in r[4] for r in rows),
                               journal=digest(rows))
                assert all(prev['journal'] == current['journal'] for prev in results
                           if prev['n'] == n and prev['mode'] == mode)
                print(current, flush=True)
                results.append(current)
table(args.output, results)
