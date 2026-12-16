"""Check completeness and equality before printing timings. No live server or model calls."""
import argparse
from collections import defaultdict
from itertools import product
import json
from math import ceil
from pathlib import Path
from statistics import median

N = (150, 500, 1000)
V = ('A', 'B', 'W', 'BW')
SEEDS = (72011, 72012, 72013)
LAB = Path(__file__).resolve().parent


def need(value, error):
    if not value:
        raise ValueError(error)


def load(file):
    return [json.loads(line) for line in file.read_text().splitlines()]


def p95(values):
    return sorted(values)[ceil(len(values) * .95) - 1]


def equal(groups, expected_keys, variants):
    need(set(groups) == expected_keys, 'missing or extra comparison group')
    for key, group in groups.items():
        need(set(group) == set(variants), (key, 'missing or extra variant'))
        for v in variants:
            need(group[v]['proof'] == group[variants[0]]['proof'], (key, v, 'proof mismatch'))


def validate(rows, seeds=SEEDS, cross=False):
    variants = ('A', 'BW') if cross else V
    modes = ('desktop',) if cross else ('engine', 'desktop')
    groups = defaultdict(dict)
    for row in rows:
        group = groups[(row['mode'], row['n'], row['seed'])]
        v = row['variant']
        need(v not in group and row['cross'] == cross, 'duplicate or wrong mode')
        group[v] = row
        p = row['proof']
        need(0 < row['first_us'] < row['month_us'] and row['rss_kib'] > 0 and
             row['open_us'] > 0 and row['open_kib'] > 0, 'missing metrics')
        need(p['rows'] > p['actions'] > 0, 'missing events')
        hashes = [p['decision_sha'], p['raw_sha']]
        if row['mode'] == 'desktop':
            need(len(row['pages']) == 2 and min(row['pages']) > 0 and 0 < p['start'] < p['rows'], 'empty WS')
            need(len(p['snapshots']) == 2 and p['digest'], 'missing snapshots')
            hashes += [p['ws_sha'], *p['snapshots']]
            trace = p['example']
            need(trace['reflected'] < trace['resolved'] <= p['rows'] and trace['effects'], 'no event trace')
            if cross:
                need(p['resumed_digest'] and p['resumed_journal']['rows'] > p['rows'], 'no continuation')
                hashes += [p['resumed_journal']['raw_sha']]
        else:
            state = p['state']
            need(state['seed'] == row['seed'] and state['now'] == 31 * 1440 and
                 state['events'] == p['rows'], 'wrong replay')
        need(all(len(h) == 64 and int(h, 16) for h in hashes), 'invalid SHA-256')
    equal(groups, set(product(modes, N, seeds)), variants)
    if not cross:
        for n, seed in product(N, seeds):
            core = groups['engine', n, seed]['A']['proof']
            desk = groups['desktop', n, seed]['A']['proof']
            need(core['state']['world'] == desk['digest'] and core['raw_sha'] == desk['raw_sha'],
                 ('engine/desktop divergence', n, seed))
    return groups


def metrics(groups):
    def values(mode, n, v, field):
        return [group[v][field] for (m, population, seed), group in sorted(groups.items())
                if m == mode and n == population]

    def middle(*args):
        return median(values(*args))

    def change(mode, n, variant, field, base='A'):
        return (middle(mode, n, variant, field) / middle(mode, n, base, field) - 1) * 100

    for mode in ('engine', 'desktop'):
        print(mode, 'n variant first_ms month_ms restart_ms rss_MiB restart_MiB | paired month vs A (%)')
        for n, v in product(N, V):
            med = [middle(mode, n, v, key) / divisor for key, divisor in
                   [('first_us', 1000), ('month_us', 1000), ('open_us', 1000),
                    ('rss_kib', 1024), ('open_kib', 1024)]]
            paired = [round((x/y-1)*100, 2) for x, y in zip(
                values(mode, n, v, 'month_us'), values(mode, n, 'A', 'month_us'))]
            print(n, v, *(round(x, 2) for x in med), '|', paired)

    for v in V[1:]:
        peak = max(change(mode, n, v, 'rss_kib') for mode, n in product(('engine', 'desktop'), N))
        wake = [change('desktop', n, v, 'first_us') for n in N]
        run = [change('desktop', n, v, 'month_us') for n in N]
        month = [change('engine', n, v, 'month_us') for n in N]
        passed = peak <= 10 and ('W' not in v or (max(wake) <= -50 and max(run) <= 5))
        passed = passed and ('B' not in v or (max(month[:2]) <= 5 and month[2] <= -5))
        print(v, 'thresholds', 'PASS' if passed else 'MISS', 'max RSS delta', round(peak, 2),
              'first/desktop/core deltas (%)', *[[round(x, 2) for x in a] for a in (wake, run, month)])


def tails(rows, matrix, archived):
    groups = defaultdict(dict)
    for r in rows:
        group = groups[(r['n'], r['seed'])]
        need(r['variant'] not in group, 'duplicate diagnostic')
        need(len(r['save_ns']) == 31 and len(r['open_us']) == 5, 'incomplete diagnostic')
        need(min(r['save_ns'] + r['open_us'] + r['day_us'] + r['main_bytes']) > 0,
             'empty diagnostic sample')
        need(len(r['day_us']) == len(r['main_bytes']) == 31 and sum(r['day_us']) == r['month_us'],
             'bad daily series')
        group[r['variant']] = r
    equal(groups, set(product(N, SEEDS)) | {(500, 53013)}, ('A', 'B'))
    for (n, seed), pair in groups.items():
        proof = pair['A']['proof']
        if seed == 53013:
            need(proof['raw_sha'] == archived['events'] and proof['decision_sha'] == archived['decisions'],
                 'old #53 journal was not reproduced')
        else:
            normal = matrix['engine', n, seed]['A']['proof']
            need(all(normal[k] == value for k, value in proof.items()), (n, seed, 'daily/weekly mismatch'))
    for n, v in product(N, ('A', 'B')):
        sample = [groups[n, seed][v] for seed in SEEDS]
        def dist(key, scale):
            values = [x / scale for r in sample for x in r[key]]
            return [round(f(values), 3) for f in (median, p95, max)]
        print('tails ms median/p95/max', n, v, 'save', dist('save_ns', 1e6),
              'restart', dist('open_us', 1e3))
        grew, stable = [], []
        for r in sample:
            sizes = r['main_bytes']
            for i in range(1, 31):
                (grew if sizes[i] > sizes[i-1] else stable).append(r['save_ns'][i]/1e6)
        print('save when main file grew/stable (day 2+), count/median ms',
              [(len(x), round(median(x), 3) if x else None) for x in (grew, stable)])
    print('53013 at 500 daily commits, month/day3 ms',
          [(r['month_us']/1000, r['day_us'][2]/1000) for r in (groups[500, 53013][v] for v in 'AB')])


def controls(rows, seed):
    need({r['exe'] for r in rows} == {'W', 'BW'} and len(rows) == 2, 'missing control')
    need(all(r['seed'] == seed and r['day31_seq'] > 0 and len(r['day32_journal']) == 64
             for r in rows), 'wrong control fixture')
    need(len({(r['day31'], r['day31_seq'], r['day32_journal']) for r in rows}) == 1,
         'control divergence')
    for r in rows:
        need(r['conflict'] == ['/api/run', '/app/api/world/close', '/app/api/quit'], 'busy guard failure')


def inherited():
    pilot = LAB.parents[1] / 'world-v5/53-scale/results/53013.jsonl'
    rows = {r['variant']: r for r in load(pilot) if r.get('n') == 500 and 'save_ns' in r}
    a, b = (rows[v] for v in 'ab')
    need(a['proof'] == b['proof'], 'old journals differ')
    def day3(r):
        return r['cumulative_us'][2] - r['cumulative_us'][1]
    month = b['cumulative_us'][-1] - a['cumulative_us'][-1]
    delta = day3(b) - day3(a)
    print('old #53 seed 53013, 500: B minus A (ms) month/day3/other days/save all days',
          month/1000, delta/1000, (month-delta)/1000, (sum(b['save_ns'])-sum(a['save_ns']))/1e6)
    old = {(r['variant'], seed): r for seed in (53011, 53012, 53013)
           for r in load(pilot.with_name(f'{seed}.jsonl')) if r.get('n') == 3000 and 'save_ns' in r}
    print('old #53, 3000: B minus A open ms by seed 53011-13',
          [(old['b', i]['open_us'] - old['a', i]['open_us'])/1000 for i in (53011, 53012, 53013)])
    for variant in ('a', 'b'):
        saves = [(ns/1e6, seed, day) for (v, seed), row in old.items() if v == variant
                 for day, ns in enumerate(row['save_ns'], 1)]
        need(len(saves) == 93, 'incomplete old save data')
        print('old #53, 3000:', variant, 'five slowest saves (ms/seed/day), first is p95',
              sorted(saves)[-5:])
    return a['proof']


def main(folder):
    archived = inherited()
    rows = load(folder / 'matrix.jsonl')
    groups = validate(rows)
    # Negative controls: the validator must reject one altered full log, a missing
    # result and a repeated result instead of reporting an attractive timing.
    for bad in (rows[1:], rows + rows[:1], [{**rows[0], 'proof': {
            **rows[0]['proof'], 'raw_sha': 'a' * 64}}, *rows[1:]]):
        try:
            validate(bad)
        except ValueError:
            continue
        raise ValueError('accepted invalid evidence')
    holdout = validate(load(folder / 'holdout.jsonl'), (72101,))
    crossed = validate(load(folder / 'cross.jsonl'), (72101,), cross=True)
    for key, pair in sorted(crossed.items()):
        before = holdout[key]['A']['proof']
        repeated = pair['A']['proof']
        need(all(repeated[k] == value for k, value in before.items()), (key, 'day-31 rerun mismatch'))
        print('cross A/BW', key, 'rows/digest after day 32:',
              repeated['resumed_journal']['rows'], repeated['resumed_digest'])
    controls(load(folder / 'controls.jsonl'), 72031)
    controls(load(folder / 'controls_clean.jsonl'), 72102)
    large = load(folder / 'large.jsonl')
    need(len(large) == 5 and large[0]['n'] == 1000 and large[0]['variant'] == 'A',
         'missing lab pilot')
    need(all(r['seed'] == 72300 and r['two_days_us'] > 0 and r['rss_kib'] > 0 and
             0 < r['db_bytes'] <= 512 << 20 and r['proof']['rows'] > 0 for r in large),
         'invalid lab fixture')
    need({(r['variant'], r['n'], r['days']) for r in large[1:]} == set(product(V, [3000], [2])),
         'missing lab variant')
    need(all(r['proof'] == large[1]['proof'] for r in large[1:]), 'lab divergence')
    for name, result in [('primary', groups), ('holdout', holdout)]:
        proofs = [pair['A']['proof'] for (mode, _, _), pair in result.items() if mode == 'engine']
        print(name, 'events / actions per arm:', sum(p['rows'] for p in proofs), sum(p['actions'] for p in proofs))
        print(name, 'one seed only: sensitivity, not primary acceptance' if name == 'holdout' else 'thresholds')
        metrics(result)
    tails(load(folder / 'tails.jsonl'), groups, archived)
    print('Recorded checks only. No fresh simulation or CI run.')


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('folder', type=Path, nargs='?', default=LAB / 'results')
    main(p.parse_args().folder)
