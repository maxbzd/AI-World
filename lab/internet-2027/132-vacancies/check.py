"""Real CLI + native Judge fixture, no SQL writes except corruption inside disposable copies."""
from pathlib import Path
import argparse, concurrent.futures as cf, json, resource, sqlite3, subprocess, tempfile,time
ap=argparse.ArgumentParser();ap.add_argument('cli',type=Path);ap.add_argument('fixture',type=Path);ap.add_argument('seed',type=int);ap.add_argument('--output',type=Path);ap.add_argument('--keep',type=Path);args=ap.parse_args()
wall_clock=time.perf_counter()
CLI,FIX=map(lambda p:str(p.resolve()),[args.cli,args.fixture]); calls=0;rejections=0;checks=0
def check(ok,why):
 global checks
 assert ok,why;checks+=1
def run(cmd,*,input=None,ok=True,jsonout=True):
 global calls,rejections
 r=subprocess.run(cmd,input=None if input is None else json.dumps(input),capture_output=True,text=True,timeout=180);calls+=1
 if ok:
  assert not r.returncode,(cmd,r.stdout,r.stderr)
  return json.loads(r.stdout) if jsonout else r.stdout
 assert r.returncode,(cmd,r.stdout);rejections+=1;return r.stderr
def sql(db,q,params=()): 
 with sqlite3.connect(db) as c:return c.execute(q,params).fetchall()
def backup(src,dst):
 with sqlite3.connect(src) as a,sqlite3.connect(dst) as b:a.backup(b)
def events(db):return sql(db,'select seq,t,kind,subject,payload from events order by seq')
def get(db,i,ok=True):return run([CLI,'vacancies','--db',str(db)],input=i,ok=ok)
def status(db):return get(db,{'type':'status'})
def view(db,a,site='linked_in'):return get(db,{'type':'view','scope':status(db)['scope'],'actor':a,'site':site})
def req(db,a,op,k=None):
 s=status(db);return {'type':'act','request':{'actor':a,'op':op,'revision':s['revision'],'scope':s['scope'],'id':k or f'k.{s["revision"]}.{a}'}}
def act(db,a,tp,**kwargs):return get(db,req(db,a,dict(type=tp,**kwargs)))['event']
def refuse(db,a,tp,**kwargs):
 before=events(db);err=get(db,req(db,a,dict(type=tp,**kwargs)),False);check(events(db)==before,('invalid command mutates',tp,err));return err
def snapshot(db):return run([FIX,'snapshot',str(db)])
def res(s,r):return next(x for x in s['residents'] if x['id']==r)
def biz(s,b):return next(x for x in s['companies'] if x['id']==b)
def advance(db,minutes):return run([FIX,'advance',str(db),str(minutes)])
def payroll(db,r):
 out=[]
 for seq,t,k,_,raw in events(db):
  v=json.loads(raw)
  if k=='payday' and v['id']==r and v['amount_minor']>0:out.append([seq,t,k,None,v['amount_minor']])
  elif k=='business_monthly':
   for x,a in v['wages']:
    if x==r and a>0:out.append([seq,t,k,v['id'],a])
 return out
def compare_policy(db,candidate):
 # Counterfactual evaluation of the SAME observed decisions, not three different simulated worlds.
 # A policy passes a checkpoint iff its projected job equals the signed native contract there.
 jobs={};applications={};authority=None;projection={k:None for k in ('apply','offer','sign')};wrong={k:0 for k in projection};n=0
 for seq,t,kind,subject,text in events(db):
  if kind!='vacancy132':continue
  r=json.loads(text)['record']['req'];o=r['op'];tp=o['type']
  if tp=='post':jobs[seq]=o['terms']['company']
  elif tp=='apply':
   applications[seq]=(r['actor'],jobs[o['vacancy']])
   if r['actor']!=candidate:continue
   projection['apply']=jobs[o['vacancy']]
  elif tp in ('offer','sign','decline','reject','interview'):
   resident,firm=applications[o['application']]
   if resident!=candidate:continue
   if tp=='offer':projection['offer']=firm
   if tp=='sign':authority=firm;projection['sign']=firm
  else:continue
  if tp!='post':
   for k in projection:wrong[k]+=projection[k]!=authority
   n+=1
 return {'method':'offline replay of exactly the same observed decisions; not a separate world or payroll forecast','checkpoints':n,'incorrect_job_checkpoints':wrong}
def post(db,own,co,site='linked_in',mode='onsite',wage=3500000):
 return act(db,own,'post',terms={'company':co['id'],'site':site,'title':'Инженер '+str(co['id']),'duties':'Проверять готовые макеты для вымышленной мастерской','city':co['city'],'wage_minor':wage,'mode':mode})
with tempfile.TemporaryDirectory(prefix='net132-local-') as temp:
 d=args.keep or Path(temp);d.mkdir(parents=True,exist_ok=True);db=d/'world.db';setup=run([FIX,'setup',str(db),str(args.seed)])
 owners=setup['ids'][:3];companies=[next(c for c in setup['companies'] if c['owner']==o) for o in owners]
 initial=snapshot(db);people={p['id'] for p in status(db)['people']}
 eligible=[r for r in initial['residents'] if r['id'] in people and r['id'] not in owners and r['employer'] is None]
 candidate=next(r for r in eligible if r['city']!=companies[1]['city']);applicant=candidate['id']
 other,visitor=[r['id'] for r in eligible if r['id']!=applicant][:2]
 start=events(db);check(not status(db)['enabled'],'off by default');check(start==events(db),'read-only status')
 get(db,{'type':'enable'}); note='CV private only selected employer '+str(args.seed)
 act(db,applicant,'resume',summary=note,automatic=False);act(db,other,'resume',summary='Архитектор платформы',automatic=False)
 old=post(db,owners[0],companies[0],mode='onsite' if companies[0]['city']==candidate['city'] else 'remote',wage=3000000);application=act(db,applicant,'apply',vacancy=old)
 before=snapshot(db);act(db,owners[0],'interview',application=application);after=snapshot(db)
 check(before==after,'interview must not change staff, clock or wallet')
 refuse(db,owners[0],'offer',application=application);refuse(db,owners[2],'reject',application=application);advance(db,45)
 act(db,owners[0],'offer',application=application);check(res(snapshot(db),applicant)['employer']==None,'offer is not hire')
 refuse(db,owners[0],'sign',application=application);act(db,applicant,'sign',application=application)
 check(res(snapshot(db),applicant)['employer']==companies[0]['id'],'initial employer')
 # Walk until old company actually pays salary. Do not fake a previously earned paycheck.
 advance(db,32*1440);pays=payroll(db,applicant);check(any(x[3]==companies[0]['id'] for x in pays),('actual previous salary missing',pays))
 s=snapshot(db);check(res(s,applicant)['employer']==companies[0]['id'],('lost original job naturally',s));oldcity=res(s,applicant)['city']
 job1=post(db,owners[1],companies[1],site='indeed',mode='remote',wage=3550000)
 job2=post(db,owners[2],companies[2],mode='onsite' if companies[2]['city']==oldcity else 'remote',wage=3400000)
 remote_onsite=post(db,owners[1],companies[1],site='indeed',mode='onsite');refuse(db,applicant,'apply',vacancy=remote_onsite)
 a1=act(db,applicant,'apply',vacancy=job1);a2=act(db,applicant,'apply',vacancy=job2)
 check(note in json.dumps(view(db,owners[1],'indeed')),'sent CV missing')
 check(note not in json.dumps(view(db,visitor,'indeed')),'CV leak')
 act(db,applicant,'resume',summary='Новое закрытое резюме',automatic=False)
 check(note in json.dumps(view(db,owners[1],'indeed')),'CV snapshot replaced')
 act(db,owners[1],'interview',application=a1);refuse(db,owners[2],'interview',application=a2);advance(db,45)
 act(db,owners[1],'offer',application=a1);act(db,owners[2],'interview',application=a2);advance(db,45);act(db,owners[2],'offer',application=a2)
 check(res(snapshot(db),applicant)['employer']==companies[0]['id'],'two offers changed employer')
 # On a native fork, withdrawal and a refusal invalidate both offered contracts but never change salary.
 fault=d/'cancel.db';run([CLI,'fork','--db',str(db),'--out',str(fault)],jsonout=False)
 bad_ticket=req(db,applicant,{'type':'sign','application':a1});get(fault,bad_ticket,False)
 act(fault,owners[1],'withdraw',vacancy=job1);refuse(fault,applicant,'sign',application=a1);act(fault,applicant,'decline',application=a2);refuse(fault,applicant,'sign',application=a2)
 check(res(snapshot(fault),applicant)['employer']==companies[0]['id'],'withdrawal/dismissal changed salary')
 history=events(db);pre=snapshot(db);ticket=req(db,applicant,{'type':'sign','application':a1},'the.signature')
 with cf.ThreadPoolExecutor(max_workers=3) as pool:receipts=list(pool.map(lambda _:get(db,ticket),range(3)))
 check(len({r['event'] for r in receipts})==1 and sum(not r['repeated'] for r in receipts)==1,receipts)
 postcheck=snapshot(db);actual=res(postcheck,applicant)
 check(actual['city']==oldcity and companies[1]['city']!=oldcity,'remote moved person')
 check(actual['employer']==companies[1]['id'] and actual['wage']==3550000,'native contract mismatch')
 check(str(applicant) not in biz(postcheck,companies[0]['id'])['staff'],'still on old payroll')
 check(biz(postcheck,companies[1]['id'])['staff'].get(str(applicant))==3550000,'not in new staff')
 check(res(pre,applicant)['cash']==actual['cash'] and all(biz(pre,c['id'])['cash']==biz(postcheck,c['id'])['cash'] for c in companies),'sign directly debited money')
 check(events(db)[:-1]==history and payroll(db,applicant)==pays,'rewrote prior wages')
 refuse(db,applicant,'sign',application=a2);check(get(db,ticket)['repeated'],'retry after reopen')
 copied=d/'restore.db';backup(db,copied);check(snapshot(copied)==postcheck,'backup changed projected state')
 fork=d/'fork.db';run([CLI,'fork','--db',str(db),'--out',str(fork)],jsonout=False);check(snapshot(fork)==postcheck,'native fork mismatch')
 # New salary must come from the native enterprise, not a payment invented by the vacancy board.
 advance(db,32*1440);allp=payroll(db,applicant);check(allp[:len(pays)]==pays and any(x[3]==companies[1]['id'] for x in allp[len(pays):]),('new native payment missing',allp))
 get(db,{'type':'disable'});check(not status(db)['enabled'],'off failed');get(db,ticket,False);get(db,{'type':'enable'});check(get(db,ticket)['repeated'],'reenable charged or duplicated')
 # Fault injection is confined to a disposable copy. Even read-only inspect must fail closed.
 corrupt=d/'bad.db';backup(copied,corrupt)
 with sqlite3.connect(corrupt) as c:c.execute("update events set payload=json_set(payload,'$.record.hire.wage_minor',7) where seq=?",(receipts[0]['event'],))
 get(corrupt,{'type':'status'},False)
 control=d/'control.db';backup(copied,control);get(control,{'type':'disable'});withheld=events(control);before_off=advance(control,2*1440);check(len(events(control))>=len(withheld),'disabled old save failed')
 policies=compare_policy(db,applicant);check(policies['incorrect_job_checkpoints']['apply']>0 and policies['incorrect_job_checkpoints']['offer']>0 and not policies['incorrect_job_checkpoints']['sign'],policies)
 out=dict(wall_seconds=round(time.perf_counter()-wall_clock,3),peak_child_RSS_KiB_Linux=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,seed=args.seed,checks=checks,cli_calls=calls,rejected=rejections,baseline_events=len(start),signature=receipts[0]['event'],replayed=2,old_company=companies[0]['id'],new_company=companies[1]['id'],resident=applicant,city=oldcity,remote_company_city=companies[1]['city'],archived_wages=pays,all_native_wages=allp,old_wallet=res(pre,applicant)['cash'],new_wallet=actual['cash'],view_private=True,restore=True,interview_no_hire=True,withdrawal_no_hire=True,two_offers=True,compared_policies=policies)
 if args.output:args.output.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
 print(json.dumps(out,ensure_ascii=False))
