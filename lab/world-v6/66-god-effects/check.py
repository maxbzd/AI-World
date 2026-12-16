"""Verify the inventory and summarize evidence emitted by core/tests/god_effects.rs.
Run from a checkout. Input: unedited --nocapture --test-threads=1 output, one per seed.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[3]
CASES = ['skill', 'extraversion', 'portrait.goals.short_term', 'portrait.memories',
         'schedule', 'district', 'cash']
DAYS = (1, 7, 30)


def inventory():
    def fields(path, name):
        code = (ROOT / path).read_text(encoding='utf-8')
        section = code.split('pub struct ' + name + ' {', 1)[1].split('\n}', 1)[0]
        return set(re.findall(r'^\s*pub (\w+):', section, re.M))

    matrix = (ROOT / 'docs/initiatives/world-v5/god-43/fields.md').read_text(encoding='utf-8')
    for path, name, count in [('core/src/world.rs', 'Resident', 72), ('core/src/life.rs', 'Path', 18)]:
        names = fields(path, name)
        missing = [n for n in names if not re.search(r'\b' + n + r'\b', matrix)]
        assert len(names) == count and not missing, (name, len(names), missing)
        print(f'{name}: {len(names)} names present in fields.md (structural check only)')

    # Keys are serde snake_case in Primitive. Keep technical names in the
    # disclosure, not in the main sentence players see about their next turn.
    model = (ROOT / 'core/src/model.rs').read_text(encoding='utf-8')
    choices = model.split('pub enum Primitive {', 1)[1].split('\n}', 1)[0]
    variants = re.findall(r'^    ([A-Z]\w*)\b', choices, re.M)
    required = {re.sub(r'(?<!^)(?=[A-Z])', '_', v).lower() for v in variants}
    ui = (ROOT / 'viewer/app/ui/god-history.js').read_text(encoding='utf-8')
    labels = ui.split('const names = {', 1)[1].split('\n};', 1)[0]
    found = set(re.findall(r"(\w+): '[^']+'", labels))
    assert required and required == found, required ^ found
    print(f'Action labels: {len(found)}')


def parse(path):
    log = path.read_text(encoding='utf-8')
    assert 'test result: ok.' in log and 'FAILED' not in log, path
    rows = [json.loads(line.split('TRACE ', 1)[1]) for line in log.splitlines() if 'TRACE {' in line]
    assert len({r['seed'] for r in rows}) == 1
    assert Counter((r['field'], r['day']) for r in rows) == Counter((k, d) for k in CASES for d in DAYS)
    for r in rows:
        assert r['input'][0] != r['input'][1]
        assert len(r['values']) == len(r['refused']) == len(r['choices']) == 2
        assert all(0 <= refused <= n for refused, n in zip(r['refused'], r['choices']))
        assert isinstance(r['different_from_diary_only'], bool)
        assert r['choice_diff'] is None or r['exact_primitive_changed']
    return rows


def summary(rows):
    for seed in sorted({r['seed'] for r in rows}):
        for day in DAYS:
            cut = [r for r in rows if r['day'] == day and r['seed'] == seed]
            changed = sum(r['choice_diff'] is not None for r in cut)
            beyond_diary = sum(r['different_from_diary_only'] for r in cut)
            unchanged = [r['field'] for r in cut if r['choice_diff'] is None]
            assert len({r['diary_only_changed_choice'] for r in cut}) == 1
            print(seed, day, 'days · vs control', changed, '/ 7 · diary alone changed:',
                  cut[0]['diary_only_changed_choice'], '· vs diary', beyond_diary,
                  '/ 7 · unchanged vs control:', ', '.join(unchanged) or 'none')


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('logs', nargs='*', type=Path)
    p.add_argument('--out', type=Path, help='write JSONL (refuses to overwrite)')
    args = p.parse_args()
    inventory()
    if args.logs:
        rows = [r for log in args.logs for r in parse(log)]
        assert len({r['seed'] for r in rows}) == len(args.logs)
        summary(rows)
        if args.out:
            with args.out.open('x', encoding='utf-8') as out:
                for row in rows:
                    print(json.dumps(row, ensure_ascii=False, sort_keys=True), file=out)
