"""Read-only CLI; exit 0 = this local path, 2 = missing/invalid evidence, NOT May acceptance."""
import argparse, json, sqlite3, sys
from collections import Counter
from pathlib import Path
from register import audit,rows,need
from gate import evaluate
def clock(db,after=0):
    need(type(after) is int and after>=0,"negative starting cursor")
    c=Counter();acts=Counter();extra=0;last=0;root=False
    for seq,t,k,s,p in rows(db):
        need(seq==last+1,'gapped calendar journal');last=seq
        if k=='world_created':
            need(not root,'multiple calendar worlds');root=True
        if seq<=after or k!='action_resolved': continue
        for a in p['actions']:
            if not a['ok']: continue
            verb=a['primitive']['kind'];acts[verb]+=a['minutes']
            if verb=='spend_time' and a['primitive'].get('activity')=='work_extra': extra+=a['minutes']
            for _,e in a['effects']:
                if e['type']=='life' and e['record']['change']=='session':
                    step=e['record']['entry'];c[step['activity']]+=step['minutes']
    need(root and after<=last,'missing world or starting cursor beyond last event')
    return dict(domestic_chores_minutes=c['chores'], recorded_work_session_minutes=c['work'],
                extra_work_action_minutes=extra,
                leisure_action_minutes=acts['leisure'],nonwork_life_session_minutes=sum(v for k,v in c.items() if k not in ('work','experience')))
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('mode',choices=['artists_v1','music','cinema_v1','clock','gate'])
    ap.add_argument('file',type=Path,nargs='?');ap.add_argument('--after',type=int,default=0)
    x=ap.parse_args()
    if x.mode=='gate':
        print(json.dumps(evaluate(x.file),ensure_ascii=False));return 2
    if x.file is None: ap.error('read-only SQLite copy required')
    try: result=clock(x.file,x.after) if x.mode=='clock' else audit(x.file,x.mode)
    except (ValueError, KeyError, IndexError, TypeError, sqlite3.Error, OSError) as e:
        print(json.dumps({'accepted':False,'reason':str(e)},ensure_ascii=False));return 2
    print(json.dumps(result,sort_keys=True,ensure_ascii=False));return 0
if __name__=='__main__':sys.exit(main())
