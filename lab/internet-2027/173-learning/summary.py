#!/usr/bin/env python3
"""Combine the six fixed lanes by seed without silently dropping refused/delayed practice."""
import collections,json,statistics,sys
trials=collections.defaultdict(dict)
for filename in sys.argv[1:]:
    with open(filename) as file:
        for line in file:
            row=json.loads(line);seed,lane=row['seed'],row['lane']
            assert lane not in trials[seed],(seed,lane);trials[seed][lane]=row
pairs=[];days=collections.defaultdict(collections.Counter)
for seed,rows in sorted(trials.items()):
    missing=sorted(set(['aa','base','off','control','lesson','repeat'])-rows.keys())
    if missing: print(json.dumps(dict(seed=seed,missing=missing)));continue
    base,src,ctl=map(rows.get,['base','lesson','control'])
    eq=lambda a,b:a['sha256']==b['sha256']
    pair=dict(seed=seed,baseevents=base['events'],offevents=rows['off']['events'],base_aa=eq(base,rows['aa']),base_off=eq(base,rows['off']),on_repeat=eq(src,rows['repeat']),
              equal_minutes=src['minutes']==ctl['minutes'],source_minutes=src['minutes'],control_minutes=ctl['minutes'],source_tuition=src['tuition_minor'],control_tuition=ctl['tuition_minor'],
              src_free_delta=src['ordinary_leisure_min']-base['ordinary_leisure_min'],src_meet_delta=src['meetings']-base['meetings'],control_free_delta=ctl['ordinary_leisure_min']-base['ordinary_leisure_min'],control_meet_delta=ctl['meetings']-base['meetings'],
              negatives=[src['rejected'],ctl['rejected']],errors=[src['errors'],ctl['errors']])
    pairs.append(pair);print(json.dumps(pair,ensure_ascii=False))
    for lane in ('lesson','control'):
        for r in rows[lane]['samples']:
            if r['attempt']:
                d=days[lane,r['at']//1440];d['completed']+=1
                d['correct']+=r['attempt']['correct'];d[r['attempt']['memory']]+=1
for key,c in sorted(days.items()):print(json.dumps(dict(lane=key[0],day=key[1],**c)))
if pairs:
    print(json.dumps(dict(complete_worlds=len(pairs),rows_verified_off=sum(x['baseevents'] for x in pairs if x['base_off']),AA=sum(x['base_aa'] for x in pairs),OFF=sum(x['base_off'] for x in pairs),repeat=sum(x['on_repeat'] for x in pairs),equal_time=sum(x['equal_minutes'] for x in pairs),matched_days=len(days))))
