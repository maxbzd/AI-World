"""One-day commits and repeated process opens from private #53-probed builds only."""
import argparse
import json
from pathlib import Path
import os
import subprocess
from tempfile import TemporaryDirectory

from matrix import ROOT, SEEDS, SIZES, cpu, check, db_size, journal, limits


def sample(exe, n, seed, data):
    db = data / 'world.db'

    def run(*flags):
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith('AIWORLD_')}
        result = subprocess.check_output([exe, '--db', db, *flags], cwd=ROOT, env=env,
                                         preexec_fn=limits, timeout=180)
        check(db_size(db) <= 512 << 20, 'disk budget')
        return [json.loads(row) for row in result.splitlines()]

    rows = run('--people', str(n), '--seed', str(seed), '--days', '31')
    check([r['day'] for r in rows[1:]] == list(range(1, 32)), 'missing days')
    check(all(r['save'][0] == 1 for r in rows[1:]), 'wrong timer count')
    log = journal(db)
    opens = []
    for _ in range(5):
        state, = run('--reopen', '--days', '0')
        check(state['state'] == rows[-1]['state'], 'replay changed state')
        opens.append(state['us'])
    check(log == journal(db), 'replay changed journal')
    cumulative = [0] + [r['us'] for r in rows[1:]]
    return dict(save_ns=[r['save'][1] for r in rows[1:]], open_us=opens, month_us=rows[-1]['us'],
                day_us=[b-a for a, b in zip(cumulative, cumulative[1:])],
                main_bytes=[r['main_bytes'] for r in rows[1:]],
                proof=dict(state=rows[-1]['state'], **log))


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('folder', type=Path)
    args = p.parse_args()
    for i, seed in enumerate([*SEEDS, 53013]):
        for j, n in enumerate(SIZES if seed != 53013 else [500]):
            reference = None
            for v in ('AB' if (i+j) % 2 == 0 else 'BA'):
                with TemporaryDirectory(prefix='tail72-') as tmp:
                    start = cpu()
                    row = sample(args.folder.resolve() / ('probe-' + v), n, seed, Path(tmp).resolve())
                    wall, busy, own, stolen = [a-b for a, b in zip(cpu(), start)]
                if reference is not None:
                    check(reference == row['proof'], 'diagnostic divergence')
                reference = row['proof']
                print(json.dumps(dict(n=n, seed=seed, variant=v, other_cores=round((busy-own)/wall, 2),
                                      stolen_cores=round(stolen/wall, 2), **row), separators=(',', ':')), flush=True)
