"""Aggregate in-game receipts. Use exactly one result per seed; never silently drop failing or missing worlds."""
import argparse,json,statistics
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('input',type=Path);p.add_argument('--first',type=int,default=151011);p.add_argument('--worlds',type=int,default=20);a=p.parse_args()
items=[json.loads(s) for s in a.input.read_text().splitlines() if s.strip()]
assert [x['seed'] for x in items]==list(range(a.first,a.first+a.worlds)), 'Incomplete or duplicate cohort'
def audit_arm(x):
    # Independent reconstruction from assigned initial opens + the recorded real actor/seq receipts.
    histories={1:{},2:{10:[0]},3:{who:[0] for who in (10,11,12,13)}}
    paid={1:0,2:500,3:3600};lossless=set();last_seq=0
    for r in x['trace']:
        who,k,day,price=r['actor'],r['publisher'],r['day'],r['price']
        assert r['seq']>last_seq and (who,day) not in lossless
        last_seq=r['seq'];lossless.add((who,day));h=histories[k].setdefault(who,[])
        assert price==(0 if h else {1:0,2:500,3:900}[k]);h.append(day);paid[k]+=price
    use={}
    for k in (1,2,3):
        h=histories[k];got=x['summary']['products'][k-1]
        recent=lambda days:any(day>33 for day in days) # open left, closed right at day 63
        for who,days in h.items():
            if recent(days):use[who]=use.get(who,0)+1
        expect=dict(opens=sum(map(len,h.values())),reach=len(h),active_30d=sum(map(recent,h.values())),
                    churn_30d=sum(any(3<day<=33 for day in days) and not recent(days) for days in h.values()),
                    first_to_return_30d=sum(days[-1]-days[0]>=30 for days in h.values()),
                    returned_after_gap_30d=sum(any(b-a>=30 for a,b in zip(days,days[1:])) for days in h.values()),
                    paid_minor_all_catalog_operations=paid[k])
        assert all(got[name]==value for name,value in expect.items()),(k,got,expect)
    assert sum(v>1 for v in use.values())==x['summary']['multi_active_30d'] and len(use)==x['summary']['unique_active_30d']
for item in items:
    for arm in ('off','audience','balanced','repeat'):audit_arm(item[arm])
out={}
for mode in ('off','audience','balanced'):
    arms=[x[mode] for x in items];get=lambda x:x['summary']['products']
    for x in arms:assert [(p['owner'],p['work']) for p in get(x)]==[(1,151),(2,151),(3,151)]
    metrics=['opens','reach','active_30d','churn_30d','first_to_return_30d','returned_after_gap_30d','paid_minor_all_catalog_operations']
    by_role={m:[sum(get(x)[i][m] for x in arms) for i in range(3)] for m in metrics}
    winners=[]
    for x in arms:
        count=[v['active_30d'] for v in get(x)]
        winners.append([i+1 for i,v in enumerate(count) if v and v==max(count)])
    out[mode]=dict(by_role=by_role,unique_active=sum(x['summary']['unique_active_30d'] for x in arms),multi_active=sum(x['summary']['multi_active_30d'] for x in arms),growth_open_count=sum(len(x['trace']) for x in arms),growth_charged=sum(x['growth_charges'] for x in arms),single_active_product_worlds=sum(sum(i['active_30d']>0 for i in get(x))==1 for x in arms),unique_winner_worlds=[sum(w==[i] for w in winners) for i in [1,2,3]],tied_worlds=sum(len(w)>1 for w in winners),worlds_no_active=sum(not w for w in winners),ordinary={k:sum(x['facts'][k] for x in arms) for k in ['ok','minutes','meet','storage']},median_arm_seconds=statistics.median(x['elapsed_s'] for x in arms))
for x in items:assert x['balanced']['trace']==x['repeat']['trace'] and x['balanced']['hash']==x['repeat']['hash']
out['equal_replays']=len(items);out['old_control_event_rows']=sum(x['unmanaged_base_aa_off'][1]['events'] for x in items);out['negative_checks']=sum(x['balanced']['negative'] for x in items);out['max_child_rss_kib']=max(x['max_child_rss_kib'] for x in items)
print(json.dumps(out,ensure_ascii=False,indent=2))
