"""Strict scoring from public logits; no llama.cpp, NumPy or checkpoint needed."""
from collections import Counter
import json
import math
from pathlib import Path
import sys

from corpus import DIGEST, LABELS, load, validate, vote


MODEL = '74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db'
METHODS = ('rules', 'base', 'rank2', 'paired')
CONTROL = 'rotated'
SCORED = (*METHODS, CONTROL)


def choose(triple):
    if len(triple) != 3 or not all(not isinstance(x, bool) and math.isfinite(x) for x in triple):
        raise ValueError('expected three finite logits')
    return LABELS[max(range(3), key=triple.__getitem__)]


def describe(pairs, guesses, known_jobs):
    if len(guesses) != 2 * len(pairs) or any(g not in ('A', 'B', 'C', '-') for g in guesses):
        raise ValueError('incomplete guesses')
    first, second = guesses[::2], guesses[1::2]
    rows = list(zip(pairs, first, second, strict=True))
    correct = [p for p, a, b in rows if p.want == a == b]
    plots = Counter(p.family for p in correct)
    return {
        'pairs': len(correct),
        'plain': sum(p.want == a for p, a, _ in rows),
        'contrast': sum(p.want == b for p, _, b in rows),
        'lost': sum(a == p.want != b for p, a, b in rows),
        'recovered': sum(b == p.want != a for p, a, b in rows),
        'same_wrong': sum(a == b != p.want for p, a, b in rows),
        'chose_refused': sum(p.refuse == b for p, _, b in rows),
        'chose_refused_B': sum(p.refuse == b == 'B' for p, _, b in rows),
        'false_B': sum((a == 'B') + (b == 'B') for p, a, b in rows if p.want != 'B'),
        'missed_B': sum((a != 'B') + (b != 'B') for p, a, b in rows if p.want == 'B'),
        'by_goal': {k: sum(p.want == k for p in correct) for k in LABELS},
        'by_job': {k: sum(p.job == k for p in correct) for k in sorted({p.job for p in pairs})},
        'seen': sum(p.job in known_jobs for p in correct),
        'unseen': sum(p.job not in known_jobs for p in correct),
        'all_goals': sum(v == 3 for v in plots.values()),
        'answers': {k: guesses.count(k) for k in 'ABC-'},
    }


def compare(summary):
    base = summary['base']
    order = sorted(METHODS, key=lambda m: (-summary[m]['pairs'], summary[m]['chose_refused']))
    fails = {}
    for name in ('rank2', 'paired'):
        s = summary[name]
        tests = {
            '51/63': s['pairs'] >= 51,
            '+6': s['pairs'] >= base['pairs'] + 6,
            'rules': s['pairs'] >= summary['rules']['pairs'],
            'B': s['by_goal']['B'] >= base['by_goal']['B'],
            'jobs': all(s['by_job'][j] >= n for j, n in base['by_job'].items()),
            'refusals': s['chose_refused'] <= 3,
            'control': s['pairs'] > summary[CONTROL]['pairs'],
        }
        fails[name] = [k for k, ok in tests.items() if not ok]
    return {'order': order, 'failed': fails}


def replay(evidence):
    if evidence['sha256_data'] != DIGEST:
        raise ValueError('different corpus')
    train, held = load('train'), load('holdout')
    validate(train + held)
    if (evidence['sha256_model'] != MODEL or evidence['train_texts'] != 2 * len(train)
            or evidence['test_texts'] != 2 * len(held)):
        raise ValueError('different model or split sizes')
    known = {p.job for p in train}
    rows = evidence['rows']
    if len(rows) != 2 * len(held):
        raise ValueError('not all cases scored')
    predictions = {m: [] for m in SCORED}
    for i, row in enumerate(rows):
        p = held[i // 2]
        if (row['id'] != p.family + p.want or type(row['variant']) is not int
                or row['variant'] != i % 2):
            raise ValueError('unexpected row ordering')
        predictions['rules'].append(vote(p.prompts()[i % 2]))
        for name in SCORED[1:]:
            predictions[name].append(choose(row[name]))
    summary = {name: describe(held, values, known) for name, values in predictions.items()}
    return {'scores': summary, **compare(summary)}


if __name__ == '__main__':
    data = json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))
    result = replay(data)
    if result != data['result']:
        raise SystemExit('Summary mismatch')
    print(json.dumps(result, ensure_ascii=False, indent=2))
