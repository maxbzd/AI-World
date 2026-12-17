"""Summarize measured JSONL; never count a missing arm or a failed trial as green."""
import json
import sys
from pathlib import Path
from statistics import median


def read(path, seeds):
    rows = [json.loads(row) for row in Path(path).read_text(encoding='utf-8').splitlines()]
    assert [row['seed'] for row in rows] == list(seeds)
    return rows


def summarize(data):
    arms = ['stock', 'off', 'on', 'repeat', 'withdraw']
    invariant = ['journal_sha256', 'ordinary', 'minute', 'monthly_works', 'actions',
                 'resolved_minutes', 'action_cash_minor', 'relation_changes']
    for record in data:
        world = record['arms']
        assert set(world) == set(arms)
        assert all(len({row[k] for row in world.values()}) == 1 for k in invariant)
        assert world['stock']['creative'] == world['off']['creative'] == 0
        assert world['on']['receipts'] == world['repeat']['receipts']
        for arm in arms[2:]:
            row = world[arm]
            assert row['creative'] == row['accepted'] == row['same_retries'] == len(row['receipts'])
            assert len({seq for seq, _, _ in row['receipts']}) == row['creative']
            kinds = [kind for _, _, kind in row['receipts']]
            assert kinds.count('invite') == kinds.count('answer') == 1
            assert kinds.count('withdraw') == int(arm == 'withdraw')
            assert len(row['rejected']) >= 5
            assert row['visible'] == row['resolved_links'] == (1 if arm == 'withdraw' else 2)
            assert (row['references'], row['shots'], row['copied_cards'], row['stale_copies']) == (
                (1, 0, 2, 1) if arm == 'withdraw' else (3, 2, 3, 0))
    print('seeds', [r['seed'] for r in data])
    print('single arm totals', {k: sum(r['arms']['stock'][k] for r in data)
                                for k in invariant[1:]})
    for arm in arms:
        trials = [r['arms'][arm] for r in data]
        print(arm, 'medians', {k: median(r[k] for r in trials)
                               for k in ['ms', 'peak_kib', 'pages_bytes']},
              'applied', sum(r['creative'] for r in trials),
              'same-id retries', sum(r.get('same_retries', 0) for r in trials),
              'rejected', sum(len(r.get('rejected', [])) for r in trials))
        if arm != 'stock':
            print('  paired deltas min/median/max:', end='')
            for key in ['ms', 'peak_kib', 'pages_bytes']:
                changes = [r['arms'][arm][key] - r['arms']['stock'][key] for r in data]
                print(' ', key, [round(x, 2) for x in [min(changes), median(changes), max(changes)]], end='')
            print()


if __name__ == '__main__':
    if not __debug__:
        sys.exit('Do not use Python -O: acceptance requires assertions.')
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent
    pilot = read(folder / 'pilot.jsonl', [13601, 13602])
    base = read(folder / 'baseline.jsonl', [13601, 13602])
    for case, original in zip(pilot, base):
        assert original['route'] == 404 and original['creative'] == 0
        assert original['journal_sha256'] == case['arms']['stock']['journal_sha256']
    summarize(pilot)
    summarize(read(folder / 'holdout.jsonl', range(13621, 13627)))
