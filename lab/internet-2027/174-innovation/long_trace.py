"""Aggregate only synthetic extension worlds produced by the documented native command."""
import json, sqlite3, sys
from pathlib import Path

out=[]
for db_path in sys.argv[1:]:
    path=Path(db_path).resolve()
    with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as db:
        n=db.execute('select count(*) from events').fetchone()[0]
        head=json.loads(db.execute("select payload from events where kind='world_created'").fetchone()[0])
        rows=[]
        for seq,t,subject,raw in db.execute("select seq,t,subject,payload from events where kind='action_resolved' and instr(payload,?)>0 order by seq",('"innovation":',)):
            for action in json.loads(raw)['actions']:
                if not (receipt:=action.get('innovation')): continue
                entries=[d['record']['entry'] for who,d in action['effects'] if who==subject and d.get('type')=='life' and d['record']['change']=='session']
                own_cash=sum(d['amount'] for who,d in action['effects'] if who==subject and d.get('type')=='cash')
                rows.append(dict(seq=seq,t=t,actor=subject,receipt=receipt,minutes=action['minutes'],cash_delta_minor=own_cash,skill_delta=[x['change'] for x in entries]))
        out.append({'seed':head['seed'],'events':n,'residents_at_start':head['residents'],'rows':rows})
print(json.dumps(out,indent=2,ensure_ascii=False))
