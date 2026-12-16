"""Validate recorded controls and recompute paired measures. Fails on missing cases."""
from pathlib import Path
import json
import statistics
import sys


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def report(folder, sha):
    return dict(sha=sha,**{name:rows(folder/(name+'.jsonl')) for name in [
        'control','repeat','fresh','negative','legacy','second','joint','compare98']})


def verify(data):
    assert len(data['sha'])==40 and all(c in '0123456789abcdef' for c in data['sha'])
    base=rows(Path(__file__).with_name('base.jsonl'))
    for label,start in [('control',101001),('repeat',101001),('fresh',101101),('negative',101201),
                        ('second',101501),('joint',101351)]:
        assert [(r['seed'],r['width']) for r in data[label]]==[(start+i,w) for i,w in enumerate([390,768,1440])]
    for b, x, y in zip(base,data['control'],data['repeat'],strict=True):
        assert b['entries']==b['handoffs']==0 and not b['route']
        assert b['before']==x['before']==y['before'] and x['after']==y['after']
    runs=data['control']+data['repeat']+data['fresh']
    for r in runs:
        assert r['world_id']!=r['clone'] and abs(r['delta'])<=1 and r['scroll']>0
        assert r['after']['minute']==r['before']['minute']+1440 and r['before']['posts']>=3
        assert r['after']['head']>r['before']['head'] and r['after']['journal']!=r['before']['journal']
    for r in data['negative']:
        assert r['external_rejected']==8 and r['long_length']>=32000 and r['stale_dropped']
        assert r['world_id']!=r['clone'] and r['old_profile_preserved']
    for r in data['second']:
        assert r['restored']==3 and r['memory_only']==4
    assert len(data['legacy'])==len(data['compare98'])==1
    assert data['legacy'][0]['widths']==[390,768,1440]
    assert data['compare98'][0]['shell_after']==0 and data['compare98'][0]['browser_after']==1
    for record in data['joint']:
        old, new = record['old_link'],record['new_link']
        assert old['address']==new['address'] and old['hops']!=new['hops']
        assert old['world_id']==new['world_id']==record['world_id']
        assert old['source']['id']==record['start']['from']
        assert old['destination']['id']==record['start']['to']!=record['transfer']['to']==new['destination']['id']
        assert record['start']['owner_before']-record['start']['owner_after']==100
        assert record['transfer']['owner_before']==record['transfer']['owner_after']
        assert record['before_start']==record['before_restart']
        assert record['calls_restart']==['follow'] and record['calls_transfer'][:3]==['follow']*3
        assert record['calls_transfer'].count('lookup')==1
    print('journeys',len(runs),'external rejected',sum(r['external_rejected'] for r in data['negative']))
    for key in ('open_ms','day_on_ms','day_off_ms','heap_delta','day_delta','scroll','delta'):
        values=[dict(**r,heap_delta=r['end_heap']-r['base_heap'],day_delta=round(r['day_on_ms']-r['day_off_ms'],1))[key] for r in runs]
        print(key,'min/median/max',min(values),statistics.median(values),max(values))


if __name__=='__main__':
    if len(sys.argv)==4:
        result=report(Path(sys.argv[1]),sys.argv[2])
        verify(result)
        Path(sys.argv[3]).write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
    else:
        verify(json.loads(Path(__file__).with_name('results.json').read_text()))
