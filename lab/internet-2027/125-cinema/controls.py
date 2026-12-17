"""Replay non-cinema controls using the *same* stop/resume schedule as the viewer.

python3 controls.py STOCK_DRIVER NEW_DRIVER CINEMA < owner.jsonl
Does not call the new feature except to check that it remains disabled.
"""
import json
from pathlib import Path
import resource
import sys
import tempfile
import time

from owner import STOCK, NEW, CINEMA, DAY, cli, details, digest, people


def control(row, directory):
    seed = row['seed']
    t = row['trace'][0]['t']
    endpoints = [t+15, t+7*DAY+15, t+9*DAY]
    for _ in range(row['wait_days']):
        endpoints.append(endpoints[-1]+DAY)
    endpoints.extend([endpoints[-1]+15, row['calendar_end']])
    assert endpoints[-3] == row['trace'][6]['t']
    assert endpoints[-2] == row['trace'][7]['t']
    assert endpoints[1] == row['week_at']
    seqs, snapshots, times = [], [], []
    for tag, engine in [('base', STOCK), ('off', NEW)]:
        path = directory / (tag+'.db')
        start = cli([engine, 'create', path, seed])
        assert start['now'] == t and start['events'] == row['baseline_events']
        assert digest(path) == row['baseline_sha']
        if tag == 'off':
            assert 'disabled' in cli([CINEMA, '--db', path, 'catalog'], refuse=True)
            assert digest(path) == row['baseline_sha']
        current = start
        run, hashes, elapsed = [], [], []
        for until in endpoints:
            before = time.perf_counter()
            current = cli([engine, 'tick', path, until-current['now']])
            elapsed.append(round(time.perf_counter()-before, 3))
            assert current['now'] == until
            run.append(current)
            hashes.append(digest(path))
        seqs.append(hashes)
        snapshots.append(run)
        times.append(elapsed)
        values, interventions = details(path, row['baseline_events'], row['viewer'], row['author'])
        assert not interventions
        relations = people(current)[row['viewer']]['relations']
    assert seqs[0] == seqs[1] and snapshots[0] == snapshots[1]
    return dict(seed=seed, stop_at=endpoints, stock_and_off_sha=seqs[0],
                stock_and_off_seconds=times, baseline=values, baseline_relations=relations,
                uninterrupted_counts_identical=(values == row['base'] and relations == row['base_relations']),
                peak_child_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)


if __name__ == '__main__':
    assert not sys.flags.optimize and len(sys.argv) == 4
    rows = [json.loads(s) for s in sys.stdin if s.strip()]
    assert rows and len({r['seed'] for r in rows}) == len(rows)
    for row in rows:
        with tempfile.TemporaryDirectory(prefix='r6-cinema-control-') as tmp:
            print(json.dumps(control(row, Path(tmp)), sort_keys=True), flush=True)
