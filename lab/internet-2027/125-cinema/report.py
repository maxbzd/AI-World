"""Produce a short comparison using only saved evidence (no simulation)."""
from collections import Counter
import json
from pathlib import Path
from statistics import median
import sys

from audit import verify

PILOT = (125001, 125002)
NEW = tuple(range(125011, 125017))


def load(path):
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    assert len(rows) == len(set(PILOT+NEW)) and {r['seed'] for r in rows} == set(PILOT+NEW)
    return {r['seed']: r for r in rows}


def summary(seeds, routes, controls):
    samples = [routes[x] for x in seeds]
    stock = [controls[x] for x in seeds]
    keys = ('action_minutes', 'leisure_minutes', 'extra_work_minutes', 'cinema_minutes',
            'social_actions', 'work_actions', 'model_royalties')
    base = Counter()
    trial = Counter()
    denied = Counter()
    for r, c in zip(samples, stock, strict=True):
        assert r['seed'] == c['seed']
        verify(r)
        assert c['stop_at'][1] == r['week_at'] and c['stop_at'][-1] == r['calendar_end']
        assert len(c['stock_and_off_sha']) == len(c['stop_at']) == 5+r['wait_days']
        base.update(c['baseline'])
        trial.update(r['own_minutes'])
        base['relations'] += c['baseline_relations']
        trial['relations'] += r['relations']
        trial['tickets'] += sum(x['amount_minor'] for x in r['trace'])
        denied.update(r['rejections'])
    amounts = {name:[base[name], trial[name]] for name in (*keys, 'relations', 'tickets')}
    compact = lambda xs: round(median(xs),3)
    return dict(seeds=seeds, total_prior_events=sum(r['baseline_events'] for r in samples),
                identical_stops=sum(len(c['stop_at']) for c in stock),
                unsplit_count_difference=sum(not c['uninterrupted_counts_identical'] for c in stock),
                denials=denied, totals_stock_then_trial=amounts,
                additional_wait_days=[r['wait_days'] for r in samples],
                max_child_kib=max(r['peak_child_kib'] for r in samples),
                median_owner_seconds=compact([r['full_cli_seconds'] for r in samples]),
                median_creation_seconds=[compact([r['stock_repeat_off_seconds'][i] for r in samples]) for i in range(3)],
                median_resumed_seconds=[compact([sum(c['stock_and_off_seconds'][i]) for c in stock]) for i in range(2)])


if __name__=='__main__':
    assert not sys.flags.optimize
    directory=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).parent
    routes=load(directory/'routes.jsonl')
    controls=load(directory/'controls.jsonl')
    if (directory/'first.jsonl').exists():
        first=json.loads((directory/'first.jsonl').read_text())
        clean=routes[PILOT[0]]
        omit={'stock_repeat_off_seconds','full_cli_seconds','peak_child_kib'}
        assert {k:v for k,v in first.items() if k not in omit} == {k:v for k,v in clean.items() if k not in omit}
    print(json.dumps({k:summary(keys,routes,controls) for k,keys in
                      [('pilot',PILOT),('holdout',NEW),('all',PILOT+NEW)]},
                      indent=2, sort_keys=True))
