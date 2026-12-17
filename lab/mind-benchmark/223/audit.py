import argparse, copy, json, re
from pathlib import Path
from run import need,BASE,SCHEMA
from collections import Counter
def readlines(p):return [json.loads(x) for x in p.read_text().splitlines()]
def validate(worlds,logs,controls,seeds,n,h):
    keys={'','-base','-resume','-observe','-replay','-housing'}
    wid=[f's{s}{k}' for s in seeds for k in keys.union({'-follow','-close','-no-close'} if s==seeds[0] else set())]
    def index(rows,k,ids):
        idx={x[k]:x for x in rows}
        need(len(idx)==len(rows) and set(idx)==set(ids),'changed planned '+k);return idx
    w=index(worlds,'world_id',wid);j=index(logs,'world_id',wid);c=index(controls,'seed',seeds)
    total_reads=0;total_effects=0;closures=[]
    for seed in seeds:
        p=f's{seed}';ctrl=c[seed];s0=j[p]['core'];end=s0['now']+h*1440;ref=j[p+'-base']
        need(re.fullmatch('[0-9a-f]{64}',ctrl['source_sha256_pre']) and ctrl['source_sha256_pre']==ctrl['source_sha256_post'],'source changed')
        need(s0['people']==n and s0['game_seed']==seed and s0['calls']==0 and s0['dossier_reads']==0,'initial population or stream mismatch')
        need(ref['core']['calls']>0 and ref['cache']>0,'no source answers')
        for k in [x for x in wid if x==p or x.startswith(p+'-')]:
            v,g=w[k],j[k];st=g['core'];parent=None if k==p else (p+'-base' if k.endswith(('-close','-no-close')) else p)
            need(v['parent_id']==parent and v['engine_sha']==BASE and v['after']==st['state'] and v['before']==(s0['state'] if parent!=p+'-base' else ref['core']['state']),'wrong ancestry or fingerprint')
            need(v['event_refs']==[k+':seq:1',k+':seq:'+str(g['events'])],'wrong event reference')
            duration=(0 if not parent else (7 if parent==p+'-base' else h))*1440
            start=ref['now'] if parent==p+'-base' else s0['now']
            need(v['horizon']==f'{duration} sim minutes' and g['now']==st['now']==start+duration,'clock or horizon mismatch')
            need(st['game_seed']==seed and 'seed='+str(seed) in v['random_streams'],'wrong stream')
            if k.endswith(('-replay','-observe','-resume')):
                need((g['events'],g['sha256'],v['after'])==(ref['events'],ref['sha256'],ref['core']['state']) and g['first_divergence'] is None,'replay event or state mismatch')
                need(st['calls']==0 and st['dossier_reads']==(h if k.endswith('-observe') else 0),'unrecorded call or missing dossier')
                total_reads+=st['dossier_reads']
            if k.endswith(('-follow','-housing')):
                d=g['first_divergence'];need(d and d['right']['kind']=='god' and d['right']['seq']==j[p]['events']+1,'unexpected first divergence')
                if k.endswith('-follow'):
                    need(st['focus_observed'] and st['calls']==0 and st['dossier_reads']==h,'subscription replay wrong')
                    total_reads+=st['dossier_reads']
                else:total_effects+=1
            if k.endswith('-close') and not k.endswith('-no-close'): closures.append(st['closure'])
        if seed==seeds[0]:
            for flag in ('empty_cache_refused_before_fresh_run','bad_clock_refused','sequence_gap_refused','midtransaction_exit73_rolled_back','wrong_cached_request_refused'):
                need(ctrl[flag] is True,'missing negative control '+flag)
    return {'worlds':len(seeds),'journal_records':len(wid),'founders_per_world':n,'days':h,
            'equal_replay_arms':len(seeds)*3,'source_files_unchanged':len(seeds),'verified_dossier_reads':total_reads,'detected_housing_interventions':total_effects,
            'first_follow_diff_minus_observe_event':c[seeds[0]]['follow_difference_excluding_only_observe_row'],'extend_7d_employer_closure':closures,
            'baseline_recorded_calls':sum(j[f's{s}-base']['core']['calls'] for s in seeds),'baseline_events':sum(j[f's{s}-base']['events'] for s in seeds),
            'launch_authorization':False,'model_quality':None}
def load(path):
    return [readlines(path/'worlds.jsonl' if (path/'worlds.jsonl').is_file() else path.parent/'worlds.jsonl'),readlines(path/'journal.jsonl'),readlines(path/'controls.jsonl')]
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('results',type=Path);ap.add_argument('--smoke',action='store_true');ap.add_argument('--corrupt',action='store_true');a=ap.parse_args()
    data=load(a.results)
    if a.corrupt:data[1][1]['core']['calls']=0
    try:print(json.dumps(validate(*data,*(([223000],8,4) if a.smoke else (list(range(223001,223009)),100,30))),sort_keys=True))
    except (ValueError,KeyError,TypeError) as e:ap.exit(2,'refused: '+str(e)+'\n')
