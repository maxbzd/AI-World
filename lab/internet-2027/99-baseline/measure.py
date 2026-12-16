"""Paired Desktop runs; no Sim internals, web accounts or self-reported pass flags."""
import argparse
import hashlib
import json
import shutil
import statistics
import tempfile
import time
import urllib.error
from pathlib import Path

from desktop import WEEK, binary, calendar, desktop, require, sha, snapshot


def files(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


def week(app, start):
    t = time.perf_counter()
    run = app('/api/run', {'days': 7})
    ms = round(1000 * (time.perf_counter() - t), 1)
    require(run['from'] == calendar(start)[:10]
            and run['to'] == calendar(start + WEEK)[:10], 'wrong interval')
    return ms


def branch(build, folder, seed, case, legacy=None):
    """Use the same process boundaries on all arms; copy the old profile while closed."""
    old = case == 'preview'
    home = build / ('preview' if old else 'social')
    mode = 'C' if case == 'C' else 'OFF'
    if case == 'upgrade':
        source, wid, week1 = legacy
        original = files(source)
        shutil.copytree(source, folder)
    else:
        with desktop(home, folder, mode) as app:
            wid = app.create(seed)
            initial = snapshot(app, wid, seed, 0)
            ms1 = week(app, 0)
            week1 = snapshot(app, wid, seed, WEEK)
        if old:
            shutil.copytree(folder, legacy)
    with desktop(home, folder, mode) as app:
        app.reopen(wid)
        require(snapshot(app, wid, seed, WEEK) == week1, f'{seed}/{case}: resume week 1')
        ms2 = week(app, WEEK)
        final = snapshot(app, wid, seed, 2 * WEEK)
        peak = app.peak_kib()
        require(final['revision'] > week1['revision'] > 61 and final['actions'] > 0, 'empty turn')
    with desktop(home, folder, mode) as app:
        app.reopen(wid)
        try:
            app('/api/run', {'days': 0})
        except urllib.error.HTTPError as e:
            require(e.code == 400, 'unexpected rejection')
        else:
            raise ValueError('invalid turn accepted')
        require(snapshot(app, wid, seed, 2 * WEEK) == final, f'{seed}/{case}: repeat/reject')
    if case == 'upgrade':
        require(original == files(source), 'old source changed')
        first = {}
    else:
        first = dict(initial=sha(initial), first_ms=ms1)
    return dict(world_id=wid, case=case, week1=sha(week1), second_ms=ms2, peak_kib=peak,
                **first, final=final), week1


def paired(build, seed):
    with tempfile.TemporaryDirectory() as t:
        parent = Path(t)
        source = parent / 'original'
        row, midway = branch(build, parent / 'preview', seed, 'preview', source)
        old = source, row['world_id'], midway
        cases = [row]
        for key in ['off', 'repeat', 'C', 'upgrade']:
            item, _ = branch(build, parent / key, seed, key, old)
            cases.append(item)
        return dict(seed=seed, cases=cases)


def check(rows, start):
    require([r['seed'] for r in rows] == list(range(start, start + 4)), 'missing seeds')
    changes = 0
    stats = {}
    for row in rows:
        items = row['cases']
        require([c['case'] for c in items] == ['preview', 'off', 'repeat', 'C', 'upgrade'],
                'missing arm')
        p, off, repeat, changed, upgrade = items
        require(len({x['initial'] for x in items[:-1]}) == 1, 'different founders')
        require(upgrade['world_id'] == p['world_id'], 'profile address')
        for sample in [off, repeat, upgrade]:
            require(sample['week1'] == p['week1'] and sample['final'] == p['final'],
                    f"{row['seed']} drifts on {sample['case']}")
        changes += int(changed['final']['journal_sha256'] != p['final']['journal_sha256'])
        for item in items:
            stats.setdefault(item['case'], []).append(item)
    require(changes == len(rows), 'C did not alter all journals')
    return {key: dict(
        **{metric: sum(i['final'][metric] for i in data)
           for metric in ('revision', 'minutes', 'resident_minor', 'following',
                          'relation_entries', 'sourced', 'actions')},
        **{metric: statistics.median(i[metric] for i in data)
           for metric in ('second_ms', 'peak_kib')}) for key, data in stats.items()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('build', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--start', type=int, required=True)
    args = parser.parse_args()
    binaries = {k: binary(args.build, k) for k in ('preview', 'social')}
    rows = []
    with args.output.open('x') as f:
        print(json.dumps(dict(binaries=binaries)), file=f, flush=True)
        for seed in range(args.start, args.start + 4):
            row = paired(args.build, seed)
            print(json.dumps(row, separators=(',', ':')), file=f, flush=True)
            rows.append(row)
            print(seed, [c['final']['revision'] for c in row['cases']], flush=True)
    print(json.dumps(check(rows, args.start), indent=2))


if __name__ == '__main__':
    main()
