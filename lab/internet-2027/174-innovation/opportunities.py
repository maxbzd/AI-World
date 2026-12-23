"""Upper bounds from synthetic journals, not eligible customers or lost sales.
Read ordinary intentions/outcomes; never award adoption based on a match.
"""
import json,sqlite3,sys
from collections import Counter
from pathlib import Path
out=[]
for arg in sys.argv[1:]:
    path=Path(arg).resolve()
    with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as db:
        seed=json.loads(db.execute("select payload from events where kind='world_created'").fetchone()[0])['seed']
        tools=[]; last={}; seen=Counter()
        for seq,t,actor,raw in db.execute("select seq,t,subject,payload from events where kind='action_resolved' order by seq"):
            for a in json.loads(raw)['actions']:
                rec=a.get('innovation',{});prim=a['primitive']
                if rec.get('op')=='build':
                    tools.append((t,actor,rec['method']))
                if a['ok'] and prim['kind']=='leisure':
                    key=actor,prim.get('subject'),prim.get('activity')
                    pub=any(owner!=actor and published<t and m['subject']==key[1] and m['from']==key[2] for published,owner,m in tools)
                    if pub:
                        seen['all_matching_leisure']+=1
                        if key in last:
                            ts,gain=last[key]
                            if 0<t-ts<=84*1440 and gain<=0: seen['also_personal_recent_nonpositive']+=1
                for who,d in a['effects']:
                    r=d.get('record',{})
                    if d.get('type')=='life' and r.get('change')=='session':
                        e=r['entry'];last[who,e['subject'],e['activity']]=e['at'],e['change']
        out.append({'seed':seed,'all_matching_leisure':seen['all_matching_leisure'],'also_personal_recent_nonpositive':seen['also_personal_recent_nonpositive']})
print(json.dumps(out,indent=2))
