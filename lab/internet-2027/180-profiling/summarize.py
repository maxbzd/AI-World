"""Read raw campaign files; intentionally reject incomplete or duplicate paired evidence."""
import argparse,json,pathlib
from campaign import logical,quant,require_equal
def summarize(paths,required):
    rows=[]; keys=set()
    for p in paths:
        j=json.loads(p.read_text()); key=(j['mode'],j['people'],j['seed'])
        if key in keys or j['status']!='equal': raise ValueError(('duplicate/incomplete',key))
        keys.add(key); runs=j['runs']; require_equal([r['state'] for r in runs.values()])
        if 'on' not in runs or 'off' not in runs: raise ValueError('missing comparison')
        states=[runs[k]['state'] for k in ['off','on']]
        row=dict(mode=key[0],population=key[1],seed=key[2],events=sum(states[0]['kinds'].values()),
                 reflections=states[0]['kinds']['reflected'],action_entries=states[0]['kinds']['action_resolved'],
                 db_bytes_per_person=round(states[0]['db_bytes']/key[1],1),evidence=p.name)
        for k in ['stock','off','on']:
            if k not in runs:continue
            r=runs[k]
            if 'month_wall_us' in r: row[k]={'month_s':round(r['month_wall_us']/1e6,4)};continue
            parts=r['parts']; ds=[x for part in parts for x in part['days']]
            if len(ds)!=r['n_days']: raise ValueError('wrong number of days')
            rss=[x['rss_peak_kib'][0] for x in ds]; peak=max(x['rss_peak_kib'][1] for x in ds)
            init=parts[0]['open']['rss_peak_kib'][0]; ns={}
            for part in parts:
                for tag,data in part['final']['stages'].items():
                    b=ns.setdefault(tag,[0,0]); b[0]+=data['calls'];b[1]+=data['ns']
            row[k]=dict(days=len(ds),sum_s=round(sum(x['us'] for x in ds)/1e6,4),
                        p50_ms=round(quant([x['us'] for x in ds],.5)/1000,2),
                        p95_ms=round(quant([x['us'] for x in ds],.95)/1000,2),
                        open_ms=[round(p['open']['open_us']/1000,2) for p in parts],
                        pack_ms=[round(p['open']['pack_us']/1000,2) for p in parts],
                        rss_start_kib=init,rss_last_kib=rss[-1],rss_peak_kib=peak,
                        rss_growth_kib_per_initial_person=round((rss[-1]-init)/key[1],2),
                        rss_peak_kib_per_initial_person=round(peak/key[1],2),
                        index=[v['final'].get('subject_index') for v in parts],
                        stages_calls_ms={tag:[n,round(ns/1e6,3)] for tag,(n,ns) in ns.items()})
        rows.append(row)
    for (seed,n) in required:
        for mode in ('month','daily'):
            if (mode,n,seed) not in keys: raise ValueError(('missing required',mode,n,seed))
    return sorted(rows,key=lambda x:(x['mode'],x['population'],x['seed']))
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('files',nargs='+',type=pathlib.Path)
    ap.add_argument('--holdout',action='store_true')
    a=ap.parse_args(); expected=[(180152,150),(180502,500),(181002,1000)] if a.holdout else []
    print(json.dumps(summarize(a.files,expected),indent=2))
