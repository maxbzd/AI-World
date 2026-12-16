"""Recalculate the reported summaries; refuse incomplete, double or stale evidence."""
import json
from math import ceil
from pathlib import Path
from statistics import median
import sys

if not __debug__:
    raise RuntimeError("assertions must be enabled")
loc=Path(__file__).parent
root=Path(sys.argv[1]) if len(sys.argv)>1 else loc


def read(name, n, folder=None):
    with ((folder or root)/(name+'.jsonl')).open() as f:
        rows=[json.loads(line) for line in f]
    assert len(rows)==n,(name,len(rows),n)
    return rows


def pair(name, n, start):
    rows=read(name,n)
    assert [r['seed'] for r in rows]==list(range(start,start+n))
    return rows


def dist(values):
    seq=sorted(values)
    return dict(n=len(seq), p50=round(median(seq),2), p95=seq[ceil(0.95*len(seq))-1])


def diff(a,b):
    return [y-x for x,y in zip(a['buyers']+a['tills'],b['buyers']+b['tills'],strict=True)]


baseline=read('baseline',3,loc)
assert [(r['model'], r['total'], r['doubles'], r['stolen'], r['missing'])
        for r in read('controls',3,loc)] == [
    ('copy',12,12,6,0), ('shared',12,0,6,0), ('shared+reserved',12,0,0,0)]
legacy,=pair('legacy',1,140400)
assert legacy['head']==17 and legacy['off_api']==404
assert not any(legacy[key] for key in ('off_links','on_offers','on_products','extra_events'))
off=pair('off',3,140001)
for a,b in zip(baseline,off):
    for k in ('seed','before','after','api','products'):
        assert a[k]==b[k],(a,b)
pilot=pair('pilot',3,140001)
holdout=pair('holdout',6,140101)
fresh=pair('fresh',6,140201)
for row,old in zip(pilot,baseline,strict=True):
    assert row['changed']['before']==old['before'] and row['off']['state']==old['after']
rows=pilot+holdout+fresh
assert len({row['changed']['before']['digest'] for row in rows})==len(rows)
for data in (holdout,fresh):
    assert len({tuple(r['changed']['order']) for r in data})==6
for row in rows:
    x=row['changed']
    assert sorted(x['order'])==['amazon','etsy','workshop']
    assert (x['buyer'],x['winner'])==(2,3)
    assert x['after']['digest']!=row['off']['state']['digest']
    assert x['after']['digest']==row['repeat']
    assert row['observer']['state']==row['off']['state']
    assert x['before']['minute']==x['paid']['minute']==0
    assert x['after']['minute']==x['pre_claim']['minute']==1440
    assert x['before']['head']+1==x['lot']==x['sale']-1==x['auction']-2==x['bid']-3
    assert x['after']['head']==x['claim']==x['pre_claim']['head']+1
    assert x['events']==5
    assert diff(x['before'],x['paid'])==[0,-12345,0,0,12345,0]
    assert diff(x['pre_claim'],x['after'])==[0,0,-12690,0,12690,0]
for run in ('race','fresh-race'):
    row,=read(run,1)
    assert row['seed']==140010 and set(row['winners'])<={'workshop','amazon','etsy'}
    assert len(row['winners'])==12 and row['concurrent_requests']==36 and row['extra_sales']==0
for run in ('edges','fresh-edges'):
    row,=read(run,1)
    assert not row['moved_pickup'] and row['withdrawn']==row['lots'][0]
    assert row['copy']=='blocked' and row['original']=='intact' and not row['retail_etsy']
    assert row['delta_minor']==[0,-12345,0,0,0,12345]
for run,seed in [('ui2',140101),('fresh-ui',140201)]:
    checked=pair(run,3,seed)
    assert [r['width'] for r in checked]==[390,768,1440]
    for r in checked:
        assert not r['external'] and not r['ui_errors'] and r['buyer_minor']==-27210 and r['till_minor']==27210
        assert (r['stale'],r['retry'],r['late'])==('rejected','replayed','ignored')
batches=pair('handover',6,140301)
assert len({tuple(r['sites']) for r in batches})==6
for r in batches:
    assert sorted(r['sites'][:3])==['amazon','etsy','workshop'] and r['sites'][3:]==['rozetka']
    assert r['remaining_free']==[[4,4],[4,3],[3,2],[2,1],[1,0],[1,1],[0,0]]
    assert r['received']==4 and r['delta_minor']==[0,-49380,0,0,49380,0]
joint=read('joint',3)
assert [r['seed'] for r in joint]==[140003,140101,140202]
for r in joint:
    assert r['lot'] < r['builder'] < r['sale']
    assert [b-a for a,b in zip(r['before'],r['after'],strict=True)]==[-12345,12345]
    assert r['rejected']==['owner','price','version','stale','withdrawn']
print(json.dumps(dict(worlds=len(rows), paired_digest_matches=len(rows),
                      same_control=len(rows),
                      items_in_batches=sum(r['received'] for r in batches),
                      combined_worlds=len(joint),
                      run_ms={k:dist(r[k]['ms'] for r in rows) for k in ('off','observer','changed')},
                      hwm_kib={k:dist(r[k]['peak_kib'] for r in rows) for k in ('off','observer','changed')},
                      repeat_ms=dist(r['repeat_ms'] for r in rows),
                      payload_bytes=dist(r['changed']['stored_bytes'] for r in rows)),
                 indent=2))
