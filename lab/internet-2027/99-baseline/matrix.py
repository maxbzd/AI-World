"""Cross-check published machine evidence by pinned Git object. No checkout, no merges."""
import csv
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path

from control import history, mutations, same
from desktop import require

ROOT = Path(__file__).resolve().parent
PINS = json.loads((ROOT / 'pins.json').read_text())


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT.parents[2], text=True, encoding='utf-8').strip()


def sha(n):
    commit = PINS['modules'][str(n)][2]
    require(commit and re.fullmatch('[0-9a-f]{40}', commit), f'no pin: {n}')
    return commit


def read(n, path):
    prefix = 'world-v7-social/' if n == 81 else 'internet-2027/'
    text = git('show', f'{sha(n)}:lab/{prefix}{n}-{path}')
    if path.endswith('.csv'):
        return list(csv.DictReader(text.splitlines()))
    if path.endswith('.jsonl'):
        return [json.loads(s) for s in text.splitlines()]
    return json.loads(text)


def overlaps():
    owners = defaultdict(list)
    for n in range(92, 99):
        if not PINS['modules'][str(n)][2]:
            continue
        git('merge-base', '--is-ancestor', PINS['base'], sha(n))
        files = git('diff', '--name-only', PINS['base'], sha(n), '--',
                    'core/', 'app/', 'server/', 'viewer/').splitlines()
        require(files, 'empty code diff')
        for file in files:
            owners[file].append(n)
    return {f: v for f, v in sorted(owners.items()) if len(v) > 1}


def registry(rows):
    require(len(rows) == 15, 'registry count')
    for r in rows:
        require(r['world_id'] == 'registry-92' and r['time'] == 288000, 'registry clock')
        require(len(set(r['apps'])) == 2 and len(r['apps']) == 2, 'registry aliases')
        same([r['sale_seq'], r['archive_seq']], [r['source_seq'] + 11, r['source_seq'] + 12],
             'registry references')
        a, b = r['before_cash']
        same(r['after_cash'], [a + 12345, b - 12345], 'registry amount')
    stable = ['seed', 'apps', 'baseline_journal', 'before', 'after_7d', 'control_after_7d',
              'sale_seq', 'before_cash', 'after_cash']
    for i, (a, b) in enumerate(zip(rows[3:9], rows[9:])):
        same([a[k] for k in stable], [b[k] for k in stable], 'registry drift')
        require(a['seed'] == 92101 + i, 'registry seeds')
    return dict(records=len(rows), repeated=6, sale_minor=12345)


def attention(rows):
    require(len(rows) == 14, 'attention count')
    for start, seed, offset, base in [(0, 95001, 420, 36), (7, 95101, 1860, 60)]:
        group = rows[start:start + 7]
        # The restart is an observation and not a new authorization.
        first, second, reopen, third, fourth, fifth, totals = group
        for i, row in enumerate((first, second, third, fourth, fifth)):
            req, result, after = row['request'], row['reply'], row['after']
            same([row['seed'], req['world_id'], req['actor'], req['command']['app_id'],
                  req['command']['duration_minutes'], req['expected_minute']],
                 [seed, 'kyiv95', 1, i + 1, 20, offset + i * 20], 'attention input')
            same(row['before']['cash_minor'], after['cash_minor'], 'attention cash')
            same([row['before']['minutes'], after['minutes']],
                 [20 * min(i, 3), 20 * min(i + 1, 3)], 'attention duration')
            same(req['expected_revision'], base - 1 + min(i, 3), 'attention revision')
            same([result['accepted'], result['cost_minutes'], result['amount_minor'],
                  result['event_refs'], result['reason'], result['revision']],
                 [i < 3, 20 if i < 3 else 0, 0, [base + i] if i < 3 else [],
                  'reserved' if i < 3 else 'daily_limit', base + min(i, 2)], 'attention receipt')
            if i < 3:
                slot = after['slot']
                same([slot['resident_id'], slot['app_id'], slot['task_ref'], slot['start_minute'],
                      slot['duration_minutes']], [1, i + 1, base + i, offset + i * 20, 20],
                     'attention slot')
        same(reopen['slot'], second['after']['slot'], 'attention restart')
        guest = reopen['guest']
        same([reopen['reopen'], reopen['minutes'], reopen['revision'], guest['accepted'],
              guest['reason'], guest['event_refs'], guest['amount_minor'], guest['cost_minutes']],
             [True, 40, base + 1, False, 'device_busy', [], 0, 0], 'attention guest')
        same([totals['seed'], totals['allowed'], totals['declined'], totals['reserved_minutes']],
             [seed, 24, 16, 480], 'attention totals')
    return dict(slots=6, daily_limit=4, device_busy=2)


def catalog(rows):
    groups = defaultdict(dict)
    for r in rows:
        group = groups[int(r['seed'])]
        require(r['variant'] not in group, 'duplicate catalog arm')
        group[r['variant']] = r
    require(set(groups) == {97001, 97002, 97003, 97501, 97502, 97503, 97504}, 'catalog seeds')
    for g in groups.values():
        require(len(g) == 8, 'catalog count')
        common = ('baseline', 'off', 'same', 'calendar', 'modern', 'empty')
        require(len({(g[k]['journal_sha256'], g[k]['events']) for k in common}) == 1,
                'catalog drift')
        launch = g['start']
        for k in ['journal_sha256', 'events', 'income_minor', 'start_seq', 'finish_seq', 'income_seq']:
            require(launch[k] == g['restart'][k], 'catalog restart')
        require(int(launch['start_seq']) < int(launch['finish_seq']) < int(launch['income_seq'])
                <= int(launch['events']) and int(launch['income_minor']) > 0,
                'catalog income evidence')
    return dict(records=len(rows), seeds=len(groups))


def shell(d):
    for key in ['control', 'repeat', 'fresh']:
        require([r['width'] for r in d[key]] == [390, 768, 1440], 'viewport')
        for row in d[key]:
            require(row['world_id'] != row['clone'] and row['scroll_delta'] == 0, 'navigation')
            a, b = row['before'], row['after']
            require(a['seed'] == b['seed'] == row['seed'] and a['minute'] + 1440 == b['minute']
                    and a['head'] < b['head'] and a['journal'] != b['journal'], 'shell step')
    for a, b in zip(d['control'], d['repeat']):
        same([a['before'], a['after']], [b['before'], b['after']], 'shell repeat')
    return dict(observations=9, repeats=3)


def inspect():
    # Artifacts from DIFFERENT worlds. Never infer a joint run from same-looking IDs.
    core = read(81, 'core/contract.json')
    traces = [read(93, f'history/measured/{phase}-trace.json')
              for phase in ['pilot', 'holdout', 'clean']]
    details = [history(row) for row in traces]
    require([row['seed'] for row in details] == [93001, 93101, 93201], 'history seeds')
    old = read(93, 'history/measured/negative.csv')
    require(len({int(r['seed']) for r in old}) == len(old) == 19 and
            all(int(r['events_added']) == 2 and int(r['debited_minor']) == 24690 for r in old),
            'old transfer evidence')
    pre94 = read(94, 'identity/before.jsonl')
    require([r['seed'] for r in pre94] == [94001, 94002, 94003], 'identity seeds')
    for row in pre94:
        same([row['quit'], row['role_after_restart'], row['publish_after_quit']['accepted'],
              row['publish_after_quit']['event_ids'], row['post_count']],
             [14, 'editor', True, [15], [1, 2]], 'pre-94 role')
    return dict(scope='artifact checks only; not a joint run', overlaps=overlaps(),
                registry92=registry(read(92, 'registry/evidence.jsonl')), history93=details,
                old_debits93=len(old), pre94_retained_roles=len(pre94),
                attention95=attention(read(95, 'attention/trace.jsonl')),
                catalog97=catalog(read(97, 'catalog/measurements.csv')),
                shell98=shell(read(98, 'shell/results.json')), mutations=mutations(traces[-1], core))


if __name__ == '__main__':
    print(json.dumps(inspect(), indent=2, sort_keys=True))
