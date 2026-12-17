#!/usr/bin/env python3
"""Matched, offline relationship experiments. No live models, no user databases."""
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import random
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
HISTORY = ROOT / 'lab/world-v5/48-relationships/validation/worlds.csv'
ARMS = 'AMSEDXRZ'
COMPARISONS = ('SM', 'EM', 'DS', 'DE', 'DM', 'XD', 'RD', 'ZD')
FIELDS = ('repeat_joint', 'repeat_contacts', 'friends', 'asks', 'mutual',
          'refused_again', 'accepted', 'paired', 'negative_wallets')


def jobs(series):
    if series == 'historical':
        with HISTORY.open(encoding='utf8') as f:
            return [(int(r['seed']), int(r['n']), int(r['days']),
                     'old' + ('M' if r['arm'] == 'B' else r['arm']))
                    for r in csv.DictReader(f)]
    start, count = {'pilot': (760001, 8), 'study': (761001, 48),
                    'owner': (762001, 4), 'reserve': (763001, 48),
                    'pace-owner': (764001, 4)}[series]
    arms = ARMS + ('PQ' if series in ('reserve', 'pace-owner') else '')
    return [(seed, 24, 180, arm) for seed in range(start, start + count) for arm in arms]


def batch(exe, lines, stop):
    req = ''.join(f'{s} {n} {d} {a} {stop}\n' for s, n, d, a in lines)
    with tempfile.TemporaryDirectory(prefix='contacts76-') as tmp:
        raw = subprocess.run([exe], input=req, text=True, encoding='utf8', cwd=tmp,
                             stdout=subprocess.PIPE, check=True)
    result = [json.loads(row) for row in raw.stdout.splitlines()]
    if len(result) != len(lines):
        raise ValueError('missing or extra journal')
    return result


def simulate(exe, series, workers, stop=0):
    cases = jobs(series)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pieces = [pool.submit(batch, exe, cases[i::workers], stop) for i in range(workers)]
        rows = [None] * len(cases)
        for i, future in enumerate(pieces):
            rows[i::workers] = future.result()
    return rows


def flatten(row):
    return {**{k: v for k, v in row.items() if k not in ('metrics', 'stories')}, **row['metrics']}


def audit(rows, series):
    if [(r['seed'], r['n'], r['days'], r['arm']) for r in rows] != jobs(series):
        raise ValueError('missing, duplicate or reordered world')
    initial = {}
    for r in rows:
        a = r['arm'].removeprefix('old')
        m = r['metrics']
        if initial.setdefault(r['seed'], r['initial']) != r['initial']:
            raise ValueError('different initial population')
        if any(type(n) is not int or n < 0 for n in m.values()):
            raise ValueError('negative or invalid count')
        if m['asks'] != m['accepted'] + m['blocked'] + m['refusals']:
            raise ValueError('date outcomes')
        if m['asks'] != m['denied_by_status'] + m['not_ready'] + m['partial'] + m['mutual']:
            raise ValueError('readiness totals')
        for participant, field in (('sender', 'not_ready'), ('recipient', 'partial')):
            if m[field] != sum(m[participant + '_' + suffix]
                               for suffix in ['pause', 'contacts', 'time', 'preference', 'trust']):
                raise ValueError('missing refusal reason')
        if not (m['meetings'] >= m['attended'] >= m['warm'] and
                m['joint'] >= m['joint_shown'] >= m['joint_warm'] and
                m['joint_shown'] >= m['joint_pairs'] >= m['repeat_joint'] and
                m['friends'] >= m['asymmetric_friends'] and
                m['friends'] >= m['friends_after_no'] and
                m['accepted'] >= m['pairs'] >= m['same'] and
                m['paired'] <= m['alive'] and
                m['paired'] == 2 * (m['accepted'] - m['splits'] - m['deaths_in_pair'])):
            raise ValueError('invalid people or meeting accounting')
        if a != 'A' and (m['accepted'] > m['mutual'] or m['inside_pause'] or m['alone_paired']):
            raise ValueError('opt-in guard')
        if a in 'CX' and m['same'] or a == 'Z' and (m['accepted'] or m['asks']):
            raise ValueError('frequency or pairing restriction')
        if a in 'ACME' and (m['joint'] or m['offers']):
            raise ValueError('activity while disabled')
    if series == 'historical':
        fields = {'no': 'refusals', 'yes': 'accepted'}
        with HISTORY.open(encoding='utf8') as f:
            for src, r in zip(csv.DictReader(f), rows, strict=True):
                values = flatten(r)
                if src['arm'] != 'A' and str(values['asymmetric_friends']) != src['friends']:
                    raise ValueError(f"friendship audit: {src['seed']} {src['arm']}")
                for k in ('initial', 'journal', 'digest', 'events', 'asks', 'yes', 'no',
                          'blocked', 'pairs', 'same', 'splits', 'married', 'alive', 'paired'):
                    key = 'marriages' if k == 'married' else fields.get(k, k)
                    if str(values[key]) != src[k]:
                        raise ValueError(f"{src['seed']} {src['arm']} {k}: {values[key]} != {src[k]}")


def differences(rows):
    lookup = {(r['arm'], r['seed']): r['metrics'] for r in rows}
    seeds = sorted({s for _, s in lookup})
    rng = random.Random(7600)
    draws = [[rng.choice(range(len(seeds))) for _ in seeds] for _ in range(2000)]
    extra = ('PS', 'QD', 'QR') if ('P', seeds[0]) in lookup else ()
    for a, b in COMPARISONS + extra:
        for key in FIELDS:
            d = [lookup[a, s][key] - lookup[b, s][key] for s in seeds]
            samples = sorted(sum(d[i] for i in draw) / len(d) for draw in draws)
            yield (a + '−' + b, key, sum(d), f'{sum(d) / len(d):.4f}',
                   f'{samples[49]:.4f}', f'{samples[1949]:.4f}',
                   sum(v > 0 for v in d), sum(v < 0 for v in d))


def write(out, rows, series):
    audit(rows, series)
    out.mkdir(exist_ok=False, parents=True)
    with (out / 'worlds.csv').open('w', newline='', encoding='utf8') as f:
        w = csv.DictWriter(f, fieldnames=list(flatten(rows[0])), lineterminator='\n')
        w.writeheader()
        w.writerows(flatten(r) for r in rows)
    arms = list(dict.fromkeys(r['arm'] for r in rows))
    summary = {arm: {k: sum(r['metrics'][k] for r in rows if r['arm'] == arm)
                     for k in rows[0]['metrics']} for arm in arms}
    for arm, metrics in summary.items():
        print(arm, {k: metrics[k] for k in FIELDS})
    (out / 'totals.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False) + '\n',
                                     encoding='utf8')
    if series != 'historical':
        with (out / 'paired.csv').open('w', newline='', encoding='utf8') as f:
            w = csv.writer(f, lineterminator='\n')
            w.writerow(['contrast', 'metric', 'delta', 'per_world', 'lo', 'hi', 'more', 'less'])
            w.writerows(differences(rows))
    # First by predeclared seed order, not the most flattering case.
    trace = {}
    targets = [('D','together_after_shared'), ('D','declined_after_shared'),
               ('D','after_refusal'), ('D','split'), ('D','friends_after_refusal'),
               ('X','asymmetric_friendship'), ('Z','repeated_activity')]
    for arm, kind in targets:
        for r in rows:
            if r['arm'] == arm and kind in r['stories']:
                trace[arm + '.' + kind] = {'seed': r['seed'], 'journal': r['journal'],
                                           **r['stories'][kind]}
                break
    if trace:
        (out / 'trace.json').write_text(json.dumps(trace, indent=2, ensure_ascii=False) + '\n',
                                        encoding='utf8')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('series', choices=('historical', 'pilot', 'study', 'owner', 'reserve', 'pace-owner'))
    p.add_argument('--exe', type=Path, default=ROOT / 'target/release/examples/relationships')
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--workers', type=int, choices=range(1, 5), default=1)
    args = p.parse_args()
    if args.out.exists():
        p.error('use a new output directory')
    exe = args.exe.resolve(strict=True)
    rows = simulate(exe, args.series, args.workers)
    if args.series in ('owner', 'pace-owner'):
        comparison = simulate(exe, args.series, args.workers, stop=61)
        if rows != comparison:
            bad = next((r['seed'], r['arm']) for r, t in zip(rows, comparison) if r != t)
            raise ValueError(f'restart diverged: {bad}')
        print(f'All {len(rows)} fresh worlds agree with day-61 restart')
    write(args.out, rows, args.series)
    print(f'{len(rows)} audited worlds -> {args.out}')


if __name__ == '__main__':
    main()
