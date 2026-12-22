from pathlib import Path
import sqlite3, json, sys, subprocess, collections, tempfile, hashlib
game=Path(sys.argv[1]).resolve()
tmp=tempfile.TemporaryDirectory(prefix='qa154-case-'); db=Path(tmp.name)/'world.db'
n=deny=0; request_number=0
def run(*args): return subprocess.run([str(game),*map(str,args)],capture_output=True,text=True,timeout=60)
def passed(r):
 if r.returncode: raise AssertionError((r.args,r.stderr[:900]))
 return r.stdout
def ck(q,reject=None):
 global n,deny
 n+=1;r=run('ownership','--db',db,'--json',json.dumps(q))
 if reject:
  assert r.returncode and reject in r.stderr,(q,r.stderr,r.stdout);deny+=1;return None
 v=json.loads(passed(r));assert 'NEVER-TRANSFER-' not in r.stdout;return v
def v(a): return ck(dict(method='view',actor=a))
def req(a,kind,**kw):
 global request_number
 request_number+=1
 x=v(a);return dict(method='act',scope=x['scope'],actor=a,snapshot=x['snapshot'],expected_revision=x['revision'],expected_minute=x['minute'],request_id='qa154case-%d'%request_number,op=dict(kind=kind,**kw))
def act(a,kind,**kw): return ck(req(a,kind,**kw))['seq']
def denial(q,text):
 with sqlite3.connect(db) as c: old=c.execute('select group_concat(payload,"|") from events order by seq').fetchone()
 ck(q,text)
 with sqlite3.connect(db) as c: assert old==c.execute('select group_concat(payload,"|") from events order by seq').fetchone()
def read(a,k,**kw):return dict(method=k,actor=a,scope=v(a)['scope'],**kw)
def app(a,k):return next(i for i in v(a)['apps'] if i['app']==k)
def export(a,p):return ck(read(a,'export',app=p))
passed(run('new','--db',db,'--seed','154759','--residents','36'))
with sqlite3.connect(db) as c:
 now=int(c.execute("select value from meta where key='now'").fetchone()[0]); groups=collections.defaultdict(list)
 for p, in c.execute("select payload from events where kind='born' order by seq"):
  p=json.loads(p)
  if now-p['born']>20*365.25*1440 and p['cash_minor']>2000 and p['body']['energy']>45 and not p.get('real',False):groups[p.get('city') or 'kyiv'].append(p['id'])
 city,ids=max(groups.items(),key=lambda i:len(i[1]));assert len(ids)>=4,groups
 s,b,m,cust=ids[-4:]
 effects=[[s,dict(type='found_business',id=18541,name='Fictional studio',archetype='services',pitch='',fit=.51,capital_minor=8000,city=city,district='podilskyi',target_staff=2,wage_minor=1010)],[s,dict(type='start_work',work=dict(id=18542,title='Fictional atlas',kind='app',quality=75.,months_left=0,published=now,income_minor=0))],[s,dict(type='message',to=m,text='NEVER-TRANSFER-FICTIONAL-18543')]]
 event=dict(type='effects',id=s,cause='assigned QA154 independent conditions',effects=effects)
 c.execute('insert into events(t,kind,subject,payload) values(?,?,?,?)',(now,'effects',s,json.dumps(event)))
p=act(s,'launch',title='Fictional atlas',company=18541,monthly_fee=67)
free=act(m,'launch',title='Fictional lighthouse',monthly_fee=0)
address=act(s,'address',app=p);item={'type':'app','app':p}
act(s,'license',app=p,author=s,work=18542)
denial(read(cust,'open_address',address=address),'unpaid period')
denial(req(cust,'bookmark',app=p,public_app=free),'unpaid period')
act(cust,'pay_period',app=p);act(cust,'bookmark',app=p,public_app=free)
assert export(cust,p)['my_public_bookmarks']==[free]
q=act(b,'offer',asset=item,price=299)
assert app(s,p)['operator']==s and v(b)['my_offers'][0]['offer']==q
act(s,'cancel',offer=q);denial(req(s,'accept',offer=q,approved_price=299),'offer unavailable')
assert not v(b)['my_offers']
act(s,'invite',app=p,member=m);act(m,'join',app=p);act(m,'dispute',app=p)
denial(req(b,'offer',asset=item,price=311),'disputed');denial(req(s,'close_service',app=p),'disputed');act(m,'resolve',app=p)
q=act(b,'offer',asset=item,price=351)
act(s,'counter',offer=q,price=307);denial(req(b,'accept',offer=q,approved_price=351),'quoted price changed')
before= v(b)['minute'];passed(run('run','--db',db,'--days','1','--mind','mock','--parallel','0')); after=v(b)['minute']; assert after>before
terms=next(o['terms'] for o in v(s)['my_offers'] if o['offer']==q);assert app(b,p)['operator']==s and terms['price']==307 and terms['consent_due']==b
cash0=(v(s)['cash_minor'],v(b)['cash_minor'])
decision=req(b,'accept',offer=q,approved_price=307);r=ck(decision);r2=ck(decision)
cash1=(v(s)['cash_minor'],v(b)['cash_minor'])
assert (cash1[0]-cash0[0],cash1[1]-cash0[1])==(307,-307) and r2['seq']==r['seq'] and r2['charged_now_minor']==0 and r2['replayed']
x=v(b);assert app(b,p)['operator']==b and next(i for i in x['companies'] if i['company']==18541)['owner']==s and next(i for i in x['addresses'] if i['address']==address)['holder']==s and next(i for i in x['published_works'] if i['work']==18542)['distribution_holder']==s
assert ck(read(b,'open_address',address=address))['licensed_public_works'][0]['author']==s
assert export(b,p)==dict(version=1,actor=b,app=p,my_public_bookmarks=[]) and export(cust,p)['my_public_bookmarks']==[free]
denial(read(s,'open_address',address=address),'unpaid period');denial(req(s,'close_service',app=p),'not owner')
act(b,'close_service',app=p);denial(read(cust,'open_address',address=address),'closed')
assert export(cust,p)['my_public_bookmarks']==[free]
act(cust,'close_account',app=p);denial(read(cust,'export',app=p),'membership closed')
passed(run('report','--db',db)); assert next(i for i in v(s)['addresses'] if i['address']==address)['active'] is False
with sqlite3.connect(db) as c:
 raw=list(c.execute("select payload from events where kind='ownership154' order by seq"))
 assert sum(json.loads(ev[0])['receipt']['op']['kind']=='accept' for ev in raw)==1
 print(json.dumps(dict(seed=154759,roles=[s,b,m,cust],start=before,end=after,sale=r['seq'],delta=[cash1[0]-cash0[0],cash1[1]-cash0[1]],ownership_events=len(raw),public_calls=n,negative_nochange=deny,checksum=hashlib.sha256(game.read_bytes()).hexdigest())))
