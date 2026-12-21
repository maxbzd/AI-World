import sys,os,json,hashlib,subprocess,sqlite3
from pathlib import Path
WD=Path(__file__).resolve().parents[4]
T=Path(os.environ.get('QA132_TARGET',str(WD/'target'/'debug'))).resolve()
D=Path(os.environ['QA132_WORK']).resolve();D.mkdir(parents=True,exist_ok=True)
def command(argv,inp=None,deny=False,raw=False):
 p=subprocess.run([str(x) for x in argv],cwd=WD,input=json.dumps(inp,ensure_ascii=False) if inp is not None else None,text=True,capture_output=True,timeout=240)
 if deny:
  assert p.returncode!=0,(argv,inp,p.stdout);return p.stderr
 assert p.returncode==0,(argv,inp,p.stdout,p.stderr)
 return p.stdout if raw else json.loads(p.stdout)
def fix(k,d,*a):return command([T/'examples/vacancy132_world',k,d,*a])
def call(d,req,deny=False):return command([T/'aiworld','vacancies','--db',d],req,deny)
def status(d):return call(d,{'type':'status'})
def request(d,actor,k,**args):
 s=status(d)
 return {'type':'act','request':{'actor':actor,'scope':s['scope'],'revision':s['revision'],'id':'independent.'+str(s['revision']+1),'op':{'type':k,**args}}}
def act(d,i,k,**args):return call(d,request(d,i,k,**args))['event']
def view(d,i,site='indeed'):return call(d,{'type':'view','scope':status(d)['scope'],'actor':i,'site':site})
def read(d):
 with sqlite3.connect('file:'+str(d)+'?mode=ro',uri=True) as c:return c.execute('select seq,t,kind,payload from events order by seq').fetchall()
def digest(rows):return hashlib.sha256(json.dumps(rows,separators=(',',':')).encode()).hexdigest()
def snap(d):return fix('snapshot',d)
def person(s,i):return next(x for x in s['residents'] if x['id']==i)
def rosters(s,i):return sorted((x['id'],x['staff'][str(i)]) for x in s['companies'] if str(i) in x['staff'])
def wallet(s):return [[(r['id'],r['cash']) for r in s[k]] for k in ('residents','companies')]
def offer(d,owner,firm,actor,site,wage):
 j=act(d,owner,'post',terms={'site':site,'company':firm,'mode':'remote','city':next(c['city'] for c in snap(d)['companies'] if c['id']==firm),'title':'Сценограф','duties':'Нарисовать городские декорации','wage_minor':wage})
 a=act(d,actor,'apply',vacancy=j);stable=snap(d);act(d,owner,'interview',application=a);assert stable==snap(d),'interview changed world'
 call(d,request(d,owner,'offer',application=a),True);fix('advance',d,'45');act(d,owner,'offer',application=a);return a,j
def ppay(d,i):
 out=[]
 for seq,t,k,raw in read(d):
  v=json.loads(raw)
  if k=='payday' and v.get('id')==i and v.get('amount_minor',0)>0:out.append([seq,t,'personal',v['amount_minor']])
  if k=='business_monthly':
   out.extend([seq,t,v['id'],money] for c,money in v['wages'] if c==i and money>0)
 return out
def backup(a,b):
 with sqlite3.connect(a) as x,sqlite3.connect(b) as y:x.backup(y)
if __name__=='__main__' and sys.argv[1:] == ['short']:
 d=D/'qa132663.db';assert not d.exists()
 src=fix('setup',d,'132663');s0=snap(d);owners=src['ids'][:3];A,B,C=[next(c for c in src['companies'] if c['owner']==o)['id'] for o in owners];s=call(d,{'type':'enable'});eligible={x['id'] for x in s['people']}
 actor,outsider=[r['id'] for r in s0['residents'] if r['id'] in eligible and r['id'] not in owners and r['employer'] is None][:2]
 cv='independent private scenic drawing 132663';newcv='NEW independent draft not submitted'
 act(d,actor,'resume',summary=cv);assert cv not in str(view(d,outsider))
 application,j=offer(d,owners[0],A,actor,'indeed',1702300)
 assert not rosters(snap(d),actor) and cv in str(view(d,owners[0])) and cv not in str(view(d,owners[1]))
 req=request(d,actor,'sign',application=application);before=snap(d);e=call(d,req);assert not e['repeated'] and call(d,req)['repeated'];first=snap(d);assert wallet(before)==wallet(first) and rosters(first,actor)==[(A,1702300)]
 appB,jb=offer(d,owners[1],B,actor,'indeed',1972000);appC,jc=offer(d,owners[2],C,actor,'linked_in',1883000)
 act(d,actor,'resume',summary=newcv);assert cv in str(view(d,owners[1])) and newcv not in str(view(d,owners[1])) and newcv not in str(view(d,outsider))
 pre=snap(d);assert rosters(pre,actor)==[(A,1702300)] and person(pre,actor)['employer']==A;rows=read(d);hb=digest(rows);req=request(d,actor,'sign',application=appB)
 for suffix in ('fork','backup'):
  dst=D/(suffix+'.db')
  if suffix=='fork':command([T/'aiworld','fork','--db',d,'--out',dst],raw=True)
  else:backup(d,dst)
  assert snap(dst)==pre and digest(read(dst))==hb
  assert 'другой мир' in call(dst,req,True)
  local=request(dst,actor,'sign',application=appB)
  rs=call(dst,local);assert rs['event']==len(rows)+1 and call(dst,local)['repeated'] and len(read(dst))==len(rows)+1
  assert rosters(snap(dst),actor)==[(B,1972000)] and wallet(snap(dst))==wallet(pre) and person(snap(dst),actor)['employer']==B
  assert cv not in str(view(dst,owners[1])) and cv not in str(view(dst,owners[2],'linked_in'))
 result=call(d,req);assert result['event']==len(rows)+1 and call(d,req)['repeated'];assert digest(read(d)[:-1])==hb;post=snap(d);assert wallet(pre)==wallet(post) and rosters(post,actor)==[(B,1972000)] and person(post,actor)['employer']==B
 assert 'lapsed' in str(view(d,actor,'linked_in'));call(d,request(d,actor,'sign',application=appC),True)
 state={'actor':actor,'outsider':outsider,'owners':owners,'A':A,'B':B,'C':C,'now':post['now'],'old_sign':e,'new_sign':result,'initial_rows':len(rows),'coincident_fork_backup':True,'native_staff':rosters(post,actor)}
 (D/'meta.json').write_text(json.dumps(state));print(json.dumps(state))
elif __name__=='__main__' and sys.argv[1:] == ['pay']:
 state=json.loads((D/'meta.json').read_text());actor=state['actor'];owners=state['owners'];A,B,C=[state[x] for x in 'ABC'];d=D/'payday.db';backup(D/'qa132663.db',d)
 # Pay the actual current employer's scheduled February wages first.
 old=fix('advance',d,str(44641-snap(d)['now']));p=ppay(d,actor);assert any(x[1]==44640 and x[2]==B for x in p),p
 before=read(d); initialwallet=wallet(old);ac,j=offer(d,owners[2],C,actor,'linked_in',2143000);pre=snap(d);req=request(d,actor,'sign',application=ac);r=call(d,req);assert call(d,req)['repeated']; switched=snap(d)
 assert rosters(switched,actor)==[(C,2143000)] and wallet(pre)==wallet(switched) and read(d)[:len(before)]==before and ppay(d,actor)==p
 until=fix('advance',d,'8640');p2=ppay(d,actor);assert p2==p and person(until,actor)['employer']==C,(p,p2)
 print(json.dumps({'time':until['now'],'salary_before_switch':p,'salary_after_six_more_days':p2,'new_employer':C,'signature':r,'old_log_preserved':True}))
