"""Recompute aggregate ASR metrics from anonymous synthetic trials. Standard library only."""
import argparse
import csv
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import re
import statistics

HERE = Path(__file__).resolve().parent


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def load_cases(name):
    path = HERE / f'{name}.tsv'
    with path.open(encoding='utf-8') as f:
        rows = list(csv.DictReader(f, delimiter='\t'))
    cases = {}
    seen = set()
    tokens = lambda s: re.findall(r'[^\W_]+', s.lower().replace('ё', 'е'))
    for row in rows:
        i = int(row['id'])
        words = tokens(row['phrase'])
        tags = []
        for group in row['facts'].split(';'):
            tag, alternatives = group.split(':', 1)
            require(tag and all(tokens(x) for x in alternatives.split('/')), f'empty fact {i}')
            require(' ' + ' '.join(tokens(alternatives.split('/')[0])) + ' ' in
                    ' ' + ' '.join(words) + ' ', f'unmatched fact {i}: {tag}')
            tags.append(tag)
        require(i not in cases and tuple(words) not in seen, 'duplicate phrase')
        seen.add(tuple(words))
        cases[i] = (row['lang'], len(words), tags, row['noise'])
    if name == 'fresh':
        require(set(cases) == set(range(1, 37)), 'incomplete input')
        require(Counter((lang, noise) for lang, _, _, noise in cases.values()) ==
                {(l, x): 9 for l in ('ru', 'uk') for x in ('0', '1')}, 'unbalanced input')
        require(sum(len(c[2]) for c in cases.values()) == 116, 'wrong number of facts')
    return cases


def verify(rows, cases, sources, arms):
    expected = {(s, a, i) for s in sources for a in arms for i in cases}
    paired = {}
    groups = defaultdict(dict)
    for row in rows:
        s, a, i = key = row['source'], row['arm'], row['n']
        require(key in expected, f'duplicate or unexpected {key}')
        expected.remove(key)
        lang, words, tags, _ = cases[i]
        require(row['lang'] == lang and row['requests'] == 0, f'language/network {key}')
        require(re.fullmatch('[0-9a-f]{64}', row['pcm']) is not None, 'invalid PCM hash')
        require(0 < row['samples'] <= 480000, 'bad duration')
        signal = row['pcm'], row['samples']
        require(paired.setdefault((s, i), signal) == signal, f'not paired {key}')
        guard = row['segments'] == 0
        require(all(math.isfinite(row[k]) and row[k] > 0 for k in ('rss', 'total'))
                and 0 <= row['asr'] <= row['total'] and (row['asr'] == 0) == guard,
                'invalid time or memory')
        require(row['blocked'] in (0, 1) and (row['blocked'] == 1 if guard else
                row['segments'] in ((1, 2, 3) if a == 'C' else (1,))), f'unexpected guard or split {key}')
        require(0 <= row['offers'] <= row['flags'], 'invalid review count')
        for prefix in ('', 'digits_'):
            errors, bits = row[prefix + 'errors'], row[prefix + 'missed']
            require(type(errors) is int and errors >= 0, 'invalid word count')
            require(len(bits) == len(tags) and set(bits) <= {'0', '1'}, 'invalid fact vector')
            if row['blocked']:
                require(errors == words and '0' not in bits and row['flags'] == 0, 'not blank')
        if row['offers'] == 0:
            require(all(row[k] == row['digits_'+k] for k in ('missed', 'errors')), 'phantom change')
        groups[s, a][i] = row
    require(not expected, f'unfinished: missing {len(expected)}')
    return groups


def summary(items, cases, prefix=''):
    def latency(key):
        times = sorted(r[key] for r in items.values())
        return [round(statistics.median(times) / 1000, 3),
                round(times[math.ceil(len(times) * .95) - 1] / 1000, 3)]
    total, lost = Counter(), Counter()
    repairs = dict(n=0, lost_first=0, lost_marker=0, lost_final=0, complete=0)
    for i, r in items.items():
        tags, bits = cases[i][2], r[prefix + 'missed']
        # In both frozen lists every self-repair is old;fix;last.
        # Last may be a name, a time, an age or an amount. Count it once;
        # an accompanying currency or name is not part of this triple.
        if 'fix' in tags or 'old' in tags:
            require(tags.count('fix') == tags.count('old') == 1, 'malformed repair')
            m = tags.index('fix')
            require(0 < m < len(tags)-1 and tags[m-1] == 'old' and
                    tags[m+1] in ('name', 'time', 'age', 'amount'), 'missing final value')
            repairs['n'] += 1
            repairs['lost_first'] += int(bits[m-1])
            repairs['lost_marker'] += int(bits[m])
            repairs['lost_final'] += int(bits[m+1])
            repairs['complete'] += bits[m-1:m+2] == '000'
        for kind, bit in zip(tags, bits):
            total[kind] += 1
            lost[kind] += int(bit)
    return dict(n=len(items), errors=sum(r[prefix+'errors'] for r in items.values()),
                words=sum(cases[i][1] for i in items),
                lost=sum(lost.values()), facts=sum(total.values()),
                complete=sum('1' not in r[prefix+'missed'] for r in items.values()),
                repairs=repairs, by_tag={k: [lost[k], total[k]] for k in sorted(total)},
                seconds=round(sum(r['samples'] for r in items.values()) / 16000, 2),
                blocked=sum(r['blocked'] for r in items.values()),
                cold=latency('total'), asr=latency('asr'), peak=max(r['rss'] for r in items.values()),
                split=sum(r['segments'] > 1 for r in items.values()),
                no_signal=sum(r['segments'] == 0 for r in items.values()),
                offers=sum(r['offers'] for r in items.values()),
                requests=sum(r['requests'] for r in items.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', type=Path, nargs='+')
    parser.add_argument('--set', choices=('fresh', 'check'), default='fresh')
    parser.add_argument('--sources', nargs='+', default=['piper', 'espeak'])
    parser.add_argument('--arms', default='ABCM')
    parser.add_argument('--details', action='store_true')
    args = parser.parse_args()
    cases = load_cases(args.set)
    rows = [json.loads(line) for path in args.files for line in path.read_text().splitlines()]
    groups = verify(rows, cases, args.sources, args.arms)
    for key, items in sorted(groups.items()):
        print(*key, json.dumps(summary(items, cases), sort_keys=True))
        if key[1] == 'C':
            print(*key, 'all conversions (not ASR)', json.dumps(summary(items, cases, 'digits_')))
        if args.details:
            for k, pos in [('ru', 0), ('uk', 0), ('0', 3), ('1', 3)]:
                subset = {i:r for i,r in items.items() if cases[i][pos] == k}
                if subset:
                    print(*key, k, json.dumps(summary(subset, cases)))


if __name__ == '__main__':
    main()
