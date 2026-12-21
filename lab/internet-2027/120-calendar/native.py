"""No external accounts. A fresh SQLite R6 world is created by the CLI, not by this harness."""
import argparse, concurrent.futures, hashlib, json, os, sqlite3, subprocess, tempfile, time
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--cli',type=Path,required=True);p.add_argument('--stock',type=Path,required=True);p.add_argument('--seed',type=int,default=120001);p.add_argument('--pack',type=Path,default=Path('data/world/kyiv-2019'));p.add_argument('--out',type=Path,required=True);arg=p.parse_args()
cli,stock,pack=arg.cli.resolve(),arg.stock.resolve(),arg.pack.resolve()
def run(exe,*args,ok=True):
 r=subprocess.run([exe,*map(str,args)],capture_output=True,text=True,timeout=90)
 if (r.returncode==0)!=ok:raise AssertionError((args,r.returncode,r.stdout[-500:],r.stderr[-700:]))
 return r.stdout if ok else r.stderr
def rows(db,sql,args=()):
 with sqlite3.connect(db) as c:return c.execute(sql,args).fetchall()
def digest(db):
 return hashlib.sha256(json.dumps(rows(db,'select * from events order by seq'),ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def game(exe,db,n=18):run(exe,'new','--db',db,'--residents',n,'--seed',arg.seed,'--pack',pack)
def play(exe,db,duration,unit='minutes'):
 return run(exe,'run','--db',db,'--pack',pack,'--mind','mock','--parallel',0,'--'+unit,duration)
def request(db,o,ok=True):
 out=run(cli,'calendar120','--db',db,'--json',json.dumps(o,ensure_ascii=False),ok=ok)
 return json.loads(out) if ok else out
def view(db,actor):return request(db,{'type':'view','actor':actor})
n=0
def packet(db,actor,op):
 global n;n+=1;v=view(db,actor)
 return {'type':'act','actor':actor,'world_id':v['world_id'],'expected_revision':v['revision'],'expected_now':v['now'],'request_id':f'req:{n}','op':op}
def action(db,actor,kind,ok=True,**kw):return request(db,packet(db,actor,{'kind':kind,**kw}),ok)
def getroom(db,actor,id):return next(r for r in view(db,actor)['rooms'] if r['id']==id)
def check(name,cond=True):
 assert cond,name;checks.append(name)
def act_for(db):
 return lambda actor,kind,**kwargs:action(db,actor,kind,**kwargs)
with tempfile.TemporaryDirectory(prefix='calendar120-') as d:
 d=Path(d);checks=[];started=time.monotonic();db=d/'played.db';a=d/'unchanged.db';b=d/'off.db';fork=d/'fork.db'
 # Negative control and reproducibility on actual native architecture.
 game(stock,a);game(cli,b);play(stock,a,4,'days');play(cli,b,4,'days')
 check('OFF native and stock 4-day event rows identical',digest(a)==digest(b));baseline=digest(a)
 count=rows(b,'select count(*) from events')[0][0];view(b,1);check('observer does not migrate or write disabled legacy world',not rows(b,"select name from sqlite_master where name like 'calendar120_%'") and rows(b,'select count(*) from events')[0][0]==count)
 game(stock,db);run(stock,'add-person','--db',db,'--name','Контроль Смены','--sex','female','--profession','factory_worker','--age',28,'--invented','--pack',pack,'--mind','mock');emp=rows(db,"select max(subject) from events where kind='born'")[0][0]
 do=act_for(db);initial=packet(db,0,{'kind':'switch','on':True});r=request(db,initial);check('repeated enable exactly one native receipt',request(db,initial)['repeated'] and r['revision']==view(db,1)['revision'])
 old=packet(db,1,{'kind':'zone','offset':15});do(1,'zone',offset=60);check('stale revision rejected','изменилось' in request(db,old,False))
 do(1,'create',service='meet',agenda='Закрытое собеседование',local_start=660,duration=30);rid=1
 invite=packet(db,1,{'kind':'invite','room':rid,'person':emp});first=request(db,invite);check('exact duplicate invite',request(db,invite)['event_refs']==first['event_refs']);check('fresh-key semantic duplicate invite',not do(1,'invite',room=rid,person=emp)['changed'])
 do(emp,'reply',room=rid,answer='accepted',local_alternative=None);check('factory worker rejects intersecting shift','сменой' in do(emp,'attend',ok=False,room=rid,delay=0));do(emp,'zone',offset=-120)
 do(emp,'reply',room=rid,answer='alternative',local_alternative=1080);do(1,'reschedule',room=rid,proposer=emp)
 m=getroom(db,emp,rid);check('reschedule reasks consent; two zones resolve to same instant',m['answer']=='invited' and m['start']==1200 and m['local_start']==1080 and getroom(db,1,rid)['local_start']==1260)
 do(1,'invite',room=rid,person=2);do(2,'reply',room=rid,answer='declined',local_alternative=None);check('invitee not automatically attending',getroom(db,2,rid)['arrival'] is None)
 do(emp,'reply',room=rid,answer='accepted',local_alternative=None);do(1,'attend',room=rid,delay=0)
 do(1,'create',service='zoom',agenda='Конфликт залов',local_start=1260,duration=30);do(1,'invite',room=2,person=emp);do(emp,'reply',room=2,answer='accepted',local_alternative=None)
 play(cli,db,1207);check('organizer waiting alone not charged',getroom(db,1,rid)['attended_minutes']==0)
 do(emp,'attend',room=rid,delay=0);check('late check-in uses real time',getroom(db,emp,rid)['arrival']==1207)
 check('same person cannot book overlapping rooms','другая встреча' in do(emp,'attend',ok=False,room=2,delay=0))
 play(cli,db,23);m=getroom(db,emp,rid);check('native clock bills exactly 23 late minutes, not 30',m['attended_minutes']==23 and len(m['event_refs'])==1);check('host incurs same time only while guest present',getroom(db,1,rid)['attended_minutes']==23)
 def debit(db,f):return rows(db,"select t,subject,json_extract(payload,'$.actions[0].minutes') from events where kind='action_resolved' and json_extract(payload,'$.intent')='Личное время' order by seq")
 check('real action resolved spans',sorted(debit(db,rid))==[(1207,1,23),(1207,emp,23)])
 do(1,'minutes',room=rid,text='Закрытый протокол семени '+str(arg.seed));check('closed transcript omitted from attendee response','recording' not in getroom(db,emp,rid))
 do(1,'recording',room=rid,person=emp,on=True);check('recording grant exposes measured native timeline',getroom(db,emp,rid)['recording']['timeline'][0]['world_intervals']==[[1207,1230]])
 do(1,'recording',room=rid,person=emp,on=False);check('withdrawn recording grant drops body','recording' not in getroom(db,emp,rid))
 do(1,'revoke',room=rid,person=emp);check('revocation drops room and agenda after fresh process',rid not in [r['id'] for r in view(db,emp)['rooms']])
 check('roster peer cannot see other agenda','Закрытое собеседование' not in json.dumps(view(db,3),ensure_ascii=False));check('neutral public journal','Закрытый протокол' not in str(rows(db,'select payload from events')))
 # New Zoom room: no host, then late admission and voluntary withdrawal.
 do(1,'create',service='zoom',agenda='Зал ожидания',local_start=1320,duration=30);z=3;do(1,'invite',room=z,person=emp);do(emp,'reply',room=z,answer='accepted',local_alternative=None);do(emp,'attend',room=z,delay=0)
 play(cli,db,35);check('Zoom no organizer: guest is waiting, no debit',getroom(db,emp,z)['waiting'] and not getroom(db,emp,z)['attended_minutes'])
 do(1,'attend',room=z,delay=0);play(cli,db,3);check('unadmitted Zoom guest still waiting',not getroom(db,emp,z)['attended_minutes']);do(1,'admit',room=z,person=emp);play(cli,db,7);do(emp,'leave',room=z);play(cli,db,15)
 check('voluntary withdrawal charges only seven minutes',getroom(db,1,z)['attended_minutes']==7 and z not in [r['id'] for r in view(db,emp)['rooms']])
 # Competing requests at the very same revision and clock: exactly one wins; rejected writes and views are silent.
 one=packet(db,1,{'kind':'zone','offset':45});two=dict(one,request_id='concurrent:two',op={'kind':'zone','offset':30})
 def race(req):return subprocess.run([str(cli),'calendar120','--db',str(db),'--json',json.dumps(req)],capture_output=True).returncode
 with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:codes=list(pool.map(race,[one,two]))
 check('concurrent CAS admits exactly one native update',codes.count(0)==1)
 ctl=packet(db,1,{'kind':'zone','offset':-15});request(db,ctl);check('same request id with different contents rejected','уже использован' in request(db,dict(ctl,op={'kind':'zone','offset':-30}),False))
 do(1,'zone',offset=60)
 # Voluntary policies on a separate future meeting; non-opted-in people remain uncommitted.
 do(1,'create',service='meet',agenda='Будущий проект',local_start=2700,duration=20)
 for actor in [4,5,6]:do(1,'invite',room=4,person=actor)
 do(4,'auto',on=True);do(5,'auto',on=True);play(cli,db,1)
 check('opt-in inhabitants decide during native run',all(getroom(db,i,4)['answer']!='invited' for i in [4,5]) and getroom(db,6,4)['answer']=='invited')
 # Reseed or copy cannot cross-command worlds. A restored database with a deliberately deleted sidecar row must fail closed.
 broken=d/'damaged.db'
 with sqlite3.connect(db) as src, sqlite3.connect(broken) as dest:
  src.backup(dest);dest.execute('delete from calendar120_state');dest.commit()
 check('corrupt private projection fails closed','Утеряна' in request(broken,{'type':'view','actor':1},False))
 invalid=d/'invalid-start.db'
 with sqlite3.connect(db) as src, sqlite3.connect(invalid) as dest:
  src.backup(dest);state=json.loads(dest.execute("select data from calendar120_state where id=1").fetchone()[0]);state['rooms']['1']['start']=2**63-1;dest.execute("update calendar120_state set data=?",(json.dumps(state),));dest.commit()
 check('damaged timestamp refused before projecting local clock','Испорчена карточка' in request(invalid,{'type':'view','actor':1},False))
 do(1,'create',service='meet',agenda='Ночной контроль',local_start=1680,duration=20);do(1,'invite',room=5,person=emp);do(emp,'reply',room=5,answer='accepted',local_alternative=None);do(emp,'attend',room=5,delay=0);do(1,'attend',room=5,delay=0)
 pr=packet(db,1,{'kind':'auto','on':True});run(cli,'fork','--db',db,'--out',fork,'--pack',pack)
 check('same-seed fork rejects past-world command','Другой мир' in request(fork,pr,False));check('fork preserves prior actual evidence',getroom(fork,1,rid)['event_refs']==getroom(db,1,rid)['event_refs'])
 play(cli,db,1440);check('night sleep wins over planned attendance',getroom(db,1,5)['attended_minutes']==0 and getroom(db,emp,5)['attended_minutes']==0);check('restart never charges twice',len(debit(db,rid))==4)
 do(0,'switch',on=False);check('OFF hides private projection',not view(db,1)['rooms']);check('disabled prevents changes','выключен' in do(1,'zone',offset=0,ok=False))
 result={'seed':arg.seed,'control_rows':count,'off_sha256':baseline,'assertions':checks,'native_debits':[list(x) for x in debit(db,rid)],'elapsed_s':round(time.monotonic()-started,3),'currency_debit':0}
 arg.out.parent.mkdir(parents=True,exist_ok=True);arg.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print(json.dumps(result,ensure_ascii=False))
