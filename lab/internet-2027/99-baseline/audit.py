"""Check a baseline evidence bundle offline. This is not a release gate that can pass."""
import argparse
import json
import re
from pathlib import Path

from control import integer, same
from desktop import PREVIEW, SOCIAL, WEEK, calendar, require
from measure import check

HERE = Path(__file__).resolve().parent
BINS = {'preview': PREVIEW, 'social': SOCIAL}


def cases(folder, label, start):
    header, *rows = [json.loads(line) for line in (folder / f'{label}.jsonl').read_text().splitlines()]
    binaries = header['binaries']
    same({k: v['commit_sha'] for k, v in binaries.items()}, BINS, 'binaries')
    for binary in binaries.values():
        require(re.fullmatch('[0-9a-f]{64}', binary['sha256']), 'binary hash')
    summary = check(rows, start)
    for row in rows:
        for arm in row['cases']:
            require(arm['world_id'] and arm['peak_kib'] > 0 and arm['second_ms'] > 0, 'empty arm')
            state = arm['final']
            same([state['minute'], state['date']], [2 * WEEK, calendar(2 * WEEK)[:10]], 'time')
            same(state['last_event'][0], state['revision'], 'last event')
            require(integer(state['revision']) > 61 and integer(state['actions']) > 0, 'empty world')
            for k in ['journal_sha256', 'state_sha256', 'wallet_sha256']:
                require(re.fullmatch('[a-f0-9]{64}', state[k]), k)
            for k in ['resident_minor', 'hero_minor', 'minutes']:
                integer(state[k])
    ui = json.loads((folder / (label + '-ui') / 'route.json').read_text())
    same(ui['binaries'], binaries, 'UI build')
    same(ui['seed'], start, 'route seed')
    same(ui['before_sha256'], rows[0]['cases'][0]['week1'], 'route world')
    require(ui['world_id'] != ui['fresh_id'], 'address')
    same(ui['preview'], ui['migrated'], 'route drift')
    same([r['width'] for r in ui['preview']], [390, 768, 1440], 'viewport')
    for item in ui['preview']:
        require(0 < item['at_minute'] <= WEEK and item['source_seq'] > 61, 'route event')
        same(item['internet_actions'], 0, 'route capability')
    retry = json.loads((folder / f'retry-{label}.json').read_text())
    switch = json.loads((folder / (label + '-switch') / 'switch.json').read_text())
    require(len(retry) == len(switch) == 2, 'negative sample count')
    for key, repeat, tab in zip(BINS, retry, switch):
        for item in (repeat, tab):
            same(item['seed'], start, 'control seed')
            same([item['commit_sha'], item['sha256']], [BINS[key], binaries[key]['sha256']], 'binary')
        require(repeat['original_id'] != repeat['world_id'] == repeat['target_ref']['world_id'],
                'retry address')
        same(repeat['target_ref']['id'], 1, 'retry actor')
        balance = integer(repeat['before'])
        same([repeat['after'], repeat['after_retry'], repeat['actual_debit_minor'],
              repeat['source_seq'], repeat['block_automatic_retry']],
             [balance - 12345, balance - 24690, 24690, [62, 63], True], 'known duplicate')
        same(tab['after'], tab['before'], 'tab identity')
        same([tab['after']['seed'], tab['after']['posts'], tab['after']['minute']],
             [start + 1000, 0, 0], 'empty world')
        require(tab['source']['world_id'] != tab['after']['world_id'], 'mixed source')
        first = ui['preview'][0]
        same([tab['source'][k] for k in ('post_id', 'source_seq', 'actor', 'minute')],
             [first[k] for k in ('post_id', 'source_seq', 'actor', 'at_minute')], 'wrong post')
        same([tab['mixed'], tab['reloaded_populated'], tab['journals_unchanged']],
             [True, True, True], 'known stale projection')
    return summary, rows


def audit(folder):
    output = {}
    for label, start in [('main', 99001), ('clean', 99101)]:
        output[label], _ = cases(folder, label, start)
    matrix = json.loads((folder / 'matrix.json').read_text())
    same({key: v['rejected_as'] for key, v in matrix['mutations'].items()},
         {k: k for k in ['world_id', 'time', 'amount', 'visibility']}, 'sensitivity')
    return dict(measurements=output, evidence='consistent, includes expected failures',
                status='BLOCKED', reasons=['stale feed', 'non-idempotent legacy operation',
                                          'no joint run of 92 through 98'])


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--folder', type=Path, default=HERE / 'evidence')
    p.add_argument('--sources', action='store_true', help='also read pinned Git objects')
    p.add_argument('--month', action='store_true', help='exit 2 on the known blocked month')
    opts = p.parse_args()
    result = audit(opts.folder)
    if opts.sources:
        from matrix import inspect
        same(inspect(), json.loads((opts.folder / 'matrix.json').read_text()), 'source evidence')
    print(json.dumps(result, indent=2))
    if opts.month:
        # A future joint review requires new evidence and a separate review of that decision.
        raise SystemExit(2)
