"""Derive aggregate evidence from independent process output. Uses no database or game code."""
import argparse, collections, json, statistics
p=argparse.ArgumentParser()
for a in ['worlds','transfer','slots']:p.add_argument(a)
args=p.parse_args()
def load(f):return [json.loads(x) for x in open(f,encoding='utf-8') if x.strip()]
worlds=load(args.worlds);tf=load(args.transfer);slots=load(args.slots)
by=collections.defaultdict(dict)
for r in worlds:
    assert r['lane'] not in by[r['seed']]
    by[r['seed']][r['lane']]=r
seeds=[173001,173011,173012,173013,173014,173015,173016]
assert sorted(by)==seeds and sorted(r['seed'] for r in tf)==seeds and sorted(r['seed'] for r in slots)==seeds
assert all(set(rows)==set('base aa off lesson control repeat'.split()) for rows in by.values())
out={}
for name in ['base','off','lesson','control','repeat']:
    rs=[by[s][name] for s in seeds]
    out[name]=dict(events=sum(r['events'] for r in rs),meetings=sum(r['meetings'] for r in rs),ordinary_leisure_min=sum(r['ordinary_leisure_min'] for r in rs),
        ordinary_actions_ok=sum(r['all_ok']-len(r['owner_actions']) for r in rs),run_median_sec=statistics.median(r['seconds'] for r in rs),
        final_three_views_median_sec=statistics.median(r['three_final_views_sec'] for r in rs),rss_max_kib=max(r['max_child_rss_kib'] for r in rs),
        final_file_median_bytes=statistics.median(r['db_bytes'] for r in rs),direct_net_cost_minor=sum(r['tuition_minor'] for r in rs),
        expected_no_write_refusals=sum(r['rejected'] for r in rs))
comparisons=[]
for s in seeds:
    r=by[s];src,ctl=r['lesson'],r['control']
    comparisons.append(dict(seed=s,aa_off=(r['base']['sha256']==r['aa']['sha256']==r['off']['sha256']),repeat=(src['sha256']==r['repeat']['sha256']),
                          equal_budget=(src['minutes']==ctl['minutes']),minutes=src['minutes'],control_minutes=ctl['minutes'],
                          source_ordinary_meeting_delta=src['meetings']-r['base']['meetings'],source_ordinary_leisure_delta=src['ordinary_leisure_min']-r['base']['ordinary_leisure_min'],
                          source_refused=src['errors'],control_refused=ctl['errors']))
def exercise(r,key):
    return None if key not in r else (r[key]['attempt'] or {}).get('memory','no skill award')
recall=[]
for r in tf:
    if 'blocked' in r:recall.append(r);continue
    _,d30,d180=r['attempts']
    recall.append(dict(seed=r['seed'],d30_unaided=exercise(d30,'no_reread'),d30_unaided_correct=d30.get('no_reread',{}).get('attempt',{}).get('correct'),
                 d30_reread=exercise(d30,'reread'),d30_reread_correct=d30.get('reread',{}).get('attempt',{}).get('correct'),
                 doubt=exercise(d30,'doubt_after_elapsed_days'),elapsed_doubt=d30.get('elapsed_days'),reported=exercise(d30,'reported_next_day'),
                 report_refused=d30.get('report_refused'),d180_unaided=exercise(d180,'no_reread'),d180_reread=exercise(d180,'reread'),later=d180.get('delayed_day')))
times=[dict(seed=r['seed'],minute=r.get('minute_180'),earlier=r.get('earlier_slots'),sourced_correct=r.get('reread_180',{}).get('attempt',{}).get('correct'),
            unaided=r.get('unaided_180',{}).get('attempt',{}).get('memory'),control_correct=r.get('no_source_180',{}).get('attempt',{}).get('correct')) for r in slots]
print(json.dumps(dict(metrics=out,comparison=comparisons,recall=recall,calendar_slots=times),ensure_ascii=False,indent=2))
