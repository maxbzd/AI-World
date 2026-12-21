"""No manual RSVP: the released native weekly scheduler decides for synthetic residents."""
import argparse,collections,json,sqlite3,statistics,subprocess,tempfile,time
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('cli',type=Path);p.add_argument('seed',type=int);p.add_argument('--residents',type=int,default=24);p.add_argument('--out',type=Path);o=p.parse_args()
root=Path(__file__).resolve().parents[3];exe=str(o.cli.resolve());elapsed=[]
with tempfile.TemporaryDirectory() as tmp:
 db=Path(tmp)/'world.db'
 def run(args,input=None):
  r=subprocess.run([exe,*map(str,args)],input=None if input is None else json.dumps(input),text=True,capture_output=True,cwd=root,timeout=180)
  assert not r.returncode,(args,r.stderr);return r.stdout
 def grp(kind,actor=0,body=None):return json.loads(run(['groups','--db',db,'--actor',actor,kind],body))
 run(['new','--db',db,'--residents',o.residents,'--seed',o.seed])
 first=grp('on');scope=first['world'];rev=first['revision'];start=first['minute']
 def op(actor,kind,**kw):
  global rev
  result=grp('act',body=dict(world=scope,revision=rev,actor=actor,key='natural-'+str(rev),action=dict(op=kind,**kw)))
  rev+=1;assert result['event']==rev;return rev
 with sqlite3.connect(db) as c:born=[json.loads(x[0]) for x in c.execute("select payload from events where kind='born'")]
 experiments={};clubids={}
 for person in born:
  a=person['id'];g=op(a,'found',surface='vk' if a%2 else 'facebook',name='Кружок '+str(a),topic='garden');clubids[a]=g
  # On weekday 09:15 a job is incompatible; at 00:00 the worker may be free.
  at=start+21*1440+(555 if a%2 else 0)
  for i in range(2):
   m=op(a,'plan',club=g,task='Проверка почвы',slots=[[at,'park'],[at+1440,'library']],minutes=45,fee=40,offline_board=False);op(a,'vote',meeting=m,slot=0);op(a,'confirm',meeting=m);experiments[m]=(a,at)
 since=time.perf_counter();run(['run','--db',db,'--days',24,'--mind','mock']);sim_seconds=time.perf_counter()-since
 with sqlite3.connect(db) as c:receipts=[(t,json.loads(x)['record']) for t,x in c.execute("select t,payload from events where kind='local121' order by seq")]
 replies=collections.Counter();last={};visited=set();times=set();traces=collections.defaultdict(list);fees=0
 for t,r in receipts:
  q=r['request'];act=q['action']
  if act['op'] not in ('arrive','respond'):continue
  assert q['key'].startswith('sim:');a=q['actor'];m=act['meeting'];assert experiments[m][0]==a
  if act['op']=='respond':
   v=act['reply'];replies[v]+=1;last[m]=v;traces[m].append({'at':t,'reply':v});assert r['spent']==0==r['minutes']
  else:
   assert last[m]=='yes' and (a,t) not in times and t==experiments[m][1] and r['spent']==40 and r['minutes']==45
   times.add((a,t));visited.add(m);fees+=r['spent'];traces[m].append({'at':t,'arrived':True})
 assert replies['yes'] and replies['no'] and visited
 assert len(visited)<sum(v=='yes' for v in last.values()),'RSVP must not guarantee attendance'
 for a in [p['id'] for p in born][:5]:
  t=time.perf_counter();v=grp('view',a);elapsed.append((time.perf_counter()-t)*1000)
  assert all(m['attended']==(m['id'] in visited) for m in v['view']['meetings'])
 result=dict(seed=o.seed,synthetic_residents=len(born),proposals=len(experiments),weekly_reply_counts=dict(replies),final_reply_counts=dict(collections.Counter(last.values())),without_reply=len(experiments)-len(last),arrived=len(visited),missed_after_yes=sum(v=='yes' for v in last.values())-len(visited),spent_minor=fees,minutes_spent=45*len(visited),double_booking=0,elapsed_sim_s=round(sim_seconds,3),cli_view_replay_ms=[round(x,2) for x in elapsed],sample=sorted(traces.items())[:6],interpretation='Owner scheduled meetings. No owner RSVP, no real-person claims. Synthetic scheduled experiment, not an organic demand estimate.')
 print(json.dumps(result,ensure_ascii=False))
 if o.out:o.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')

