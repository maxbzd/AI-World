"""Post-hoc only: inspect one case and the cost of guessing when rules abstain."""
import argparse
from collections import Counter
import json
from pathlib import Path

from corpus import load, vote
from score import SCORED, choose, describe, replay


def audit(report):
    if replay(report) != report['result']:
        raise ValueError('recorded result and logits differ')
    held = load('holdout')
    seen = {p.job for p in load('train')}
    names = SCORED[1:]
    votes = [vote(t) for p in held for t in p.prompts()]
    guesses = {m: [choose(row[m]) for row in report['rows']] for m in names}
    table = {}
    for i, p in enumerate(held):
        pair = slice(2 * i, 2 * i + 2)
        table[p.family + p.want] = {
            'texts': p.prompts(), 'want': p.want, 'refuse': p.refuse,
            'rules': ''.join(votes[pair]),
            **{name: ''.join(pred[pair]) for name, pred in guesses.items()},
        }
    after = {}
    for name, pred in guesses.items():
        filled = [g if v == '-' else v for v, g in zip(votes, pred, strict=True)]
        stats = describe(held, filled, seen)
        after[name] = {
            'filled_with': dict(Counter(g for g, v in zip(pred, votes) if v == '-')),
            'pairs': stats['pairs'], 'business_pairs': stats['by_goal']['B'],
            'false_B': stats['false_B'], 'chose_refused': stats['chose_refused'],
            'correct_then_forbidden_before_routing': sum(
                a == p.want and b == p.refuse
                for p, a, b in zip(held, pred[::2], pred[1::2], strict=True)),
        }
    return table, after


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('file', type=Path)
    cli.add_argument('--case', help='family and desired class, e.g. h06C')
    args = cli.parse_args()
    cases, diagnostic = audit(json.loads(args.file.read_text(encoding='utf8')))
    if args.case and args.case not in cases:
        cli.error('unknown case')
    result = cases[args.case] if args.case else {'post_hoc_not_holdout_score': diagnostic}
    print(json.dumps(result, indent=2, ensure_ascii=False))
