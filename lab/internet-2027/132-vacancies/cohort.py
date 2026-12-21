"""Separate ordinary baseline, A/A, feature-off, and synthetic opt-in cohort."""
from pathlib import Path
import json, sqlite3, tempfile, subprocess, sys, collections, hashlib, time
cli,fixture,stock=[str(Path(x).resolve()) for x in sys.argv[1:4]];seed=int(sys.argv[4])
def cmd(args,data=None):return subprocess.run(args,input=json.dumps(data) if data else None,capture_output=True,text=True,check=True,timeout=240).stdout
def call(db,data):return json.loads(cmd([cli,'vacancies','--db',str(db)],data))
def log(db):
 with sqlite3.connect(db) as c: rows=c.execute('select seq,t,kind,subject,payload from events order by seq').fetchall()
 out=[]
 for seq,t,k,s,p in rows:
  v=json.loads(p)
  if k=='vacancy132':v['record']['req']['scope']='<world instance>'
  out.append([seq,t,k,s,v])
 return out
def backup(src,dst):
 with sqlite3.connect(src) as a,sqlite3.connect(dst) as b:a.backup(b)
def digest(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
with tempfile.TemporaryDirectory(prefix='vacancy132-cohort-') as tmp:
 d=Path(tmp);initial=d/'initial.db';setup=json.loads(cmd([fixture,'setup',str(initial),str(seed)]));cases={}
 for arm in ('stock','AA','off','on','on2'):
  dst=d/(arm+'.db');backup(initial,dst)
  if arm in ('on','on2'):
   s=call(dst,{'type':'enable'})
   for who in setup['ids']:
    # Participation, seed and capital interventions are explicit and identical across the pair.
    s=call(dst,{'type':'status'});call(dst,{'type':'act','request':{'id':f'enrol.{who}','scope':s['scope'],'revision':s['revision'],'actor':who,'op':{'type':'resume','summary':'Готов попробовать оплачиваемую работу в своём городе или удалённо.','automatic':True}}})
  elif arm=='off':call(dst,{'type':'disable'})
  before=time.monotonic()
  cmd([stock if arm in ('stock','AA') else cli,'run','--db',str(dst),'--days','56','--parallel','0','--mind','mock'])
  elapsed=time.monotonic()-before;rows=log(dst);decisions=collections.Counter(r[4]['record']['req']['op']['type'] for r in rows if r[2]=='vacancy132' and r[4]['record']['req']['id'].startswith('sim.'))
  cases[arm]={'sha256':digest(rows),'rows':len(rows),'sample_seconds_not_benchmark':round(elapsed,3),'automatic':dict(sorted(decisions.items()))}
 assert cases['stock']['sha256']==cases['off']['sha256']==cases['AA']['sha256'],cases
 assert cases['on']['sha256']==cases['on2']['sha256'],cases
 print(json.dumps({'seed':seed,'days':56,'participants':len(setup['ids']),'preparation':'three real Judge-funded synthetic companies; six opted-in residents, no scripted applications/decisions','arms':cases}))
