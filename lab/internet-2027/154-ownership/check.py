"""Actual native CLI on disposable generated worlds. Only seed_fixture injects tagged, public test preconditions."""
import argparse,collections,concurrent.futures,hashlib,json,os,sqlite3,subprocess,tempfile,time
from pathlib import Path
game=stock=args=None
def proc(bin,*cmd):return subprocess.run([bin,*map(str,cmd)],text=True,capture_output=True,timeout=120)
def ok(r):assert r.returncode==0,(r.args,r.stderr);return r.stdout
def digest(db):
 with sqlite3.connect(db) as c:
  rows=list(c.execute('select seq,t,kind,subject,payload from events order by seq'))
 return len(rows),hashlib.sha256(json.dumps(rows,ensure_ascii=False).encode()).hexdigest()
def roles(db):
 with sqlite3.connect(db) as c:
  g=collections.defaultdict(list)
  for raw, in c.execute("select payload from events where kind='born' order by seq"):
   b=json.loads(raw); now=int(c.execute("select value from meta where key='now'").fetchone()[0])
   if (now-b['born'])/(365.25*1440)>=19 and b['cash_minor']>2000 and b['body']['energy']>28:g[b.get('city') or 'kyiv'].append(b['id'])
  city,ids=max(g.items(),key=lambda pair:len(pair[1]));assert len(ids)>=4,(city,ids)
 return city,ids[:4]
def seed_fixture(db,city,s,b):
 # Assigned legacy simulator events, NOT organically generated businesses, private messages or works.
 with sqlite3.connect(db) as c:
  t=int(c.execute("select value from meta where key='now'").fetchone()[0])
  terms=dict(id=881,name='Лабораторная мастерская',archetype='services',pitch='',fit=.5,capital_minor=5000,city=city,district='podilskyi',target_staff=1,wage_minor=1000)
  deltas=[[s,dict(type='found_business',**terms)],[s,dict(type='found_business',**dict(terms,id=882))],[b,dict(type='stake',business=882,pct=.2)],[s,dict(type='start_work',work=dict(id=773,title='Публичное приложение',kind='app',quality=60.,months_left=0,published=t,income_minor=111))],[s,dict(type='message',to=b,text='PRIVATE-CANARY-154')]]
  e=dict(type='effects',id=s,cause='assigned native test preconditions',effects=deltas)
  c.execute("insert into events(t,kind,subject,payload) values(?,?,?,?)",(t,'effects',s,json.dumps(e,ensure_ascii=False)))
class Desk:
 def __init__(self,db):self.db=db;self.n=0;self.refused=0;self.lat=[]
 def raw(self,q):
  start=time.perf_counter();r=proc(game,'ownership','--db',self.db,'--json',json.dumps(q,ensure_ascii=False));self.lat.append((time.perf_counter()-start)*1000);return r
 def query(self,q):v=json.loads(ok(self.raw(q)));assert 'PRIVATE-CANARY' not in json.dumps(v);return v
 def view(self,a):return self.query(dict(method='view',actor=a))
 def read(self,a,method,**kw):return self.query(dict(method=method,actor=a,scope=self.view(a)['scope'],**kw))
 def req(self,a,kind,**kw):
  v=self.view(a);self.n+=1;return dict(method='act',scope=v['scope'],actor=a,snapshot=v['snapshot'],expected_revision=v['revision'],expected_minute=v['minute'],request_id=f'request-{self.n}',op=dict(kind=kind,**kw))
 def act(self,a,kind,**kw):return self.query(self.req(a,kind,**kw))['seq']
 def no(self,q,err):
  before=digest(self.db);r=self.raw(q);assert r.returncode and err in r.stderr and digest(self.db)==before,(q,r.stdout,r.stderr);self.refused+=1
 def deny(self,a,kind,err,**kw):self.no(self.req(a,kind,**kw),err)
def experiment(home):
 db=home/'game.db'; control=home/'control.db'
 ok(proc(stock,'new','--db',db,'--seed',args.seed,'--residents','24'));ok(proc(game,'new','--db',control,'--seed',args.seed,'--residents','24'))
 legacy=digest(db);assert legacy==digest(control)
 city,(s,b,m,u)=roles(db);d=Desk(db)
 assert d.view(s)['apps']==[] and digest(db)==legacy and ok(proc(stock,'report','--db',db))==ok(proc(game,'report','--db',db))
 with sqlite3.connect(db) as c:c.execute("insert into meta(key,value) values('studio','pending')")
 d.no(dict(method='view',actor=s),'world not started')
 with sqlite3.connect(db) as c:c.execute("delete from meta where key='studio'")
 seed_fixture(db,city,s,b);start=digest(db);cash=lambda a:d.view(a)['cash_minor']
 sale=lambda a,asset,price:d.act(a,'offer',asset=asset,price=price)
 def qt(q,actor):return next(z for z in d.view(actor)['my_offers'] if z['offer']==q)
 def acquire(asset,from_,to_,price):q=sale(to_,asset,price);d.act(from_,'accept',offer=q,approved_price=price)
 stale=d.req(s,'launch',title='Ветка до восстановления',monthly_fee=0)
 with sqlite3.connect(db) as c:c.execute("update events set payload=replace(payload,'assigned native test preconditions','assigned restored preconditions') where seq=?",(start[0],))
 d.no(stale,'different saved continuation')
 app=d.act(s,'launch',title='Открытый справочник',company=881,monthly_fee=97)
 other=d.act(m,'launch',title='Другая мастерская',monthly_fee=0)
 d.deny(s,'launch','upstream owns licence',title='Второй счёт',work=773,monthly_fee=97)
 src=d.act(s,'launch',title='Изданное приложение',work=773,monthly_fee=0)
 address=d.act(s,'address',app=app);asset=dict(type='app',app=app)
 d.deny(b,'offer','disputed or outstanding equity',asset=dict(type='company',company=882),price=250)
 d.deny(b,'close_service','not owner',app=app);d.deny(b,'bookmark','unpaid period',app=app,public_app=other)
 d.act(s,'invite',app=app,member=m);d.deny(u,'join','no invitation',app=app);d.act(m,'join',app=app)
 q=sale(b,asset,300);assert d.view(u)['my_offers']==[] and qt(q,s)['terms']['price']==300
 d.act(m,'dispute',app=app);d.deny(s,'accept','offer unavailable',offer=q,approved_price=300);d.deny(b,'offer','disputed',asset=asset,price=250)
 d.act(m,'resolve',app=app);q=sale(b,asset,340);d.act(s,'counter',offer=q,price=400);d.deny(s,'accept','consent',offer=q,approved_price=400)
 d.act(s,'license',app=app,author=s,work=773);d.act(m,'feature',app=app,public_app=other)
 d.act(u,'pay_period',app=app);d.act(u,'bookmark',app=app,public_app=other)
 x=d.read(u,'open_address',address=address);assert x['licensed_public_works'][0]['author']==s and x['featured_public_apps']==[other]
 d.deny(u,'pay_period','already covered',app=app)
 original=(cash(s),cash(b));d.deny(b,'accept','explicit quoted price',offer=q);d.deny(b,'accept','quoted price changed',offer=q,approved_price=340);req=d.req(b,'accept',offer=q,approved_price=400)
 os.environ['AIWORLD_OWNERSHIP']='0'
 try:d.no(req,'mutations disabled');assert d.view(b)['revision']==req['expected_revision']
 finally:os.environ.pop('AIWORLD_OWNERSHIP',None)
 # Raise from the DB engine: ensure no success reported and no wallet/registry partial application.
 with sqlite3.connect(db) as c:c.execute("create trigger interrupted before insert on events when new.kind='ownership154' begin select raise(abort,'interrupted'); end;")
 d.no(req,'interrupted')
 with sqlite3.connect(db) as c:c.execute('drop trigger interrupted')
 with concurrent.futures.ThreadPoolExecutor(2) as pool:rs=[f.result() for f in [pool.submit(d.raw,req),pool.submit(d.raw,req)]]
 received=[json.loads(ok(x)) for x in rs];assert sorted(x['charged_now_minor'] for x in received)==[0,400]
 new=(cash(s),cash(b));assert (new[0]-original[0],new[1]-original[1])==(400,-400)
 snap=digest(db);assert d.query(req)['replayed'] and digest(db)==snap
 d.no(dict(req,request_id='stale'),'stale');d.no(dict(req,op=dict(kind='cancel',offer=q)),'conflict')
 d.no(dict(req,scope='unrelated'),'wrong save')
 x=d.view(b);assert {a['app']:a for a in x['apps']}[app]['operator']==b and {c['company']:c['owner'] for c in x['companies']}[881]==s and x['addresses'][0]['holder']==s and x['published_works'][0]['distribution_holder']==s
 assert d.read(b,'export',app=app)['my_public_bookmarks']==[] and d.read(u,'export',app=app)['my_public_bookmarks']==[other]
 d.deny(s,'close_service','not owner',app=app);d.deny(b,'revoke','not distribution holder',app=app,author=s,work=773)
 acquire(dict(type='address',address=address),s,m,100)
 acquire(dict(type='work_right',author=s,work=773),s,m,120);d.act(m,'revoke',app=app,author=s,work=773);assert d.read(u,'open_address',address=address)['licensed_public_works']==[]
 acquire(dict(type='company',company=881),s,m,140)
 assert {p['company']:p['owner'] for p in d.view(m)['companies']}[881]==m and d.view(b)['addresses'][0]['holder']==m and d.view(b)['published_works'][0]['author']==s
 d.act(m,'leave',app=app);d.deny(m,'feature','curation unavailable',app=app,public_app=src)
 d.act(b,'close_service',app=app);d.no(dict(method='open_address',scope=d.view(u)['scope'],actor=u,address=address),'closed')
 assert d.read(u,'export',app=app)['my_public_bookmarks']==[other]
 d.act(u,'close_account',app=app);d.no(dict(method='export',scope=d.view(u)['scope'],actor=u,app=app),'membership closed')
 d.no(dict(method='export',scope=d.view(b)['scope'],actor=b,app=app,viewer=u),'unknown field')
 d.deny(b,'pay_period','closed',app=app)
 copied=home/'fork.db';ok(proc(game,'fork','--db',db,'--out',copied));e=Desk(copied);e.no(req,'wrong save')
 assert e.view(m)['companies']==d.view(m)['companies'] and e.view(b)['apps']==d.view(b)['apps']
 ok(proc(game,'report','--db',copied))
 # The trusted native history, not an independent receipt, determines every amount.
 with sqlite3.connect(copied) as c:
  seq=received[0]['seq'];raw=c.execute('select payload from events where seq=?',(seq,)).fetchone()[0];row=json.loads(raw);row['receipt']['payment']['minor']+=1;c.execute('update events set payload=? where seq=?',(json.dumps(row),seq))
 e.no(dict(method='view',actor=b),'receipt mismatch');assert proc(game,'report','--db',copied).returncode
 with sqlite3.connect(copied) as c:c.execute('update events set payload=?,kind=? where seq=?',(raw,'other_header',seq))
 assert 'ownership index mismatch' in proc(game,'report','--db',copied).stderr
 with sqlite3.connect(copied) as c:c.execute("update events set kind='ownership154' where seq=?",(seq,));c.execute('delete from events where seq=(select max(seq) from events)')
 assert proc(game,'report','--db',copied).returncode
 e.refused+=2
 return dict(seed=args.seed,legacy_rows=legacy[0],roles=[s,b,m,u],source_revision=start[0],app=app,other=other,source_app=src,asset_sale_seq=received[0]['seq'],payment=400,refund=0,retry_payment=0,change_in_two_wallets=[new[0]-original[0],new[1]-original[1]],refusals=d.refused+e.refused,events=digest(db),read_write_calls=len(d.lat),median_cli_ms=round(sorted(d.lat)[len(d.lat)//2],2),archive_bytes=db.stat().st_size)
if __name__=="__main__":
 P=argparse.ArgumentParser();P.add_argument('--game',required=True,type=Path);P.add_argument('--stock',required=True,type=Path);P.add_argument('--seed',required=True,type=int);args=P.parse_args()
 game,stock=args.game.resolve(),args.stock.resolve()
 with tempfile.TemporaryDirectory(prefix='net154-campaign-') as t:
  print(json.dumps(experiment(Path(t)),ensure_ascii=False))
