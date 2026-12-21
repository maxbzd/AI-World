# Full CLI-only independent acceptance. SQL is used only for reading and SQLite.backup.
import json,sqlite3,pathlib,sys,subprocess,tempfile,os
import argparse
ap=argparse.ArgumentParser(description='Independent owner-CLI acceptance; no writes to any existing DB.')
ap.add_argument('--repo',type=pathlib.Path,default=pathlib.Path.cwd(),help='clean current AI World checkout')
ap.add_argument('--current-bin-dir',type=pathlib.Path,required=True,help='directory containing current aiworld and fixture executables')
ap.add_argument('--v1-bin-dir',type=pathlib.Path,help='763fc050 binaries, named aiworld and fixture (legacy test only)')
ap.add_argument('--work-root',type=pathlib.Path,required=True,help='parent for a new unique disposable world directory')
ap.add_argument('mode',choices=['legacy','fresh','holdout14'])
ap.add_argument('seed',type=int)
args=ap.parse_args()
if args.mode=='legacy' and not args.v1_bin_dir:ap.error('legacy mode needs --v1-bin-dir')
src=args.current_bin_dir.resolve();old=args.v1_bin_dir.resolve() if args.v1_bin_dir else None
seed=args.seed;mode=args.mode;Q=args.work_root.resolve();Q.mkdir(parents=True,exist_ok=True)
os.chdir(args.repo.resolve())
D=pathlib.Path(tempfile.mkdtemp(prefix=f'{mode}-{seed}-',dir=Q)); db=D/'world.db'
def run(*args,fail=False):
 p=subprocess.run(list(map(str,args)),capture_output=True,text=True)
 assert (p.returncode!=0)==fail, (args[:4],p.returncode,p.stderr[-450:])
 return p.stderr if fail else p.stdout
def j(*args):return json.loads(run(*args))
def st(bin,db):return j(bin/'fixture','state',db)
def allrows(db):
 with sqlite3.connect(f'file:{db}?mode=ro',uri=True) as con:return con.execute('select seq,t,kind,subject,payload from events order by seq').fetchall()
def seal(db):
 with sqlite3.connect(f'file:{db}?mode=ro',uri=True) as con:return con.execute("select value from meta where key='licensing170-seal'").fetchone()
def cmd(bin,db,i,body,fail=False):
 s=run(bin/'aiworld','licensing','--db',db,'--enable','--actor',i,'--json',json.dumps(body),fail=fail)
 return s if fail else json.loads(s)
def desk(bin,db,i):return cmd(bin,db,i,dict(mode='desk'))
def req(bin,db,i,k,op):
 z=desk(bin,db,i);return dict(mode='submit',request=dict(key=k,op=op,expected=z['revision'],world=z['world'],minute=z['minute']))
def sub(bin,db,i,k,op):return cmd(bin,db,i,req(bin,db,i,k,op))['receipt']
def view(bin,db,g,service,right='show'):return cmd(bin,db,b,dict(mode='view',grant=g,world=desk(bin,db,b)['world'],service=service,right=right))
def deny(bin,db,i,q):
 rows=allrows(db);ss=st(bin,db);den=cmd(bin,db,i,q,True)
 assert ss==st(bin,db) and rows==allrows(db);return den.strip().splitlines()[-1]
def backup(a,b):
 with sqlite3.connect(f'file:{a}?mode=ro',uri=True) as x, sqlite3.connect(b) as y:x.backup(y)
def money(bin,db):
 z=st(bin,db);return [z['balances'][str(i)] for i in [a,c,b]]+[z['firms'][str(f)]]
def delt(before,after):return [x-y for x,y in zip(after,before)]
def op(g,s,uid='screening-45',r='show'):
 o=dict(op='use',grant=g,service=s,right=r)
 if uid is not None:o['usage']=uid
 return o
t=old if mode=='legacy' else src
run(t/'aiworld','new','--db',db,'--seed',seed,'--residents',16)
run(t/'aiworld','run','--db',db,'--days',7 if mode!='holdout14' else 14)
fi=j(t/'fixture','stage',db);a,b,c,f=[fi[k] for k in ['author','operator','team','publisher']];first=st(t,db)['employers'][str(a)]
now=cmd(t,db,a,dict(mode='init'))['minute'];A=dict(operator=b,key='small-hall');B=dict(operator=b,key='second-hall')
terms=dict(work=1,service=A,rights=['show','translate'],start=now,end=now+1440,author_bp=5000,team=[dict(resident=c,bp=2500)],publisher=dict(account=dict(company=f),bp=2500),price_minor=3)
g=sub(t,db,a,'old-grant',dict(op='grant',terms=terms))['seq']
h=sub(t,db,a,'new-grant',dict(op='grant',terms=terms|dict(service=B,start=now+1440,end=now+365*1440,price_minor=5)))['seq']
assert view(t,db,g,A)['allowed'] and not view(t,db,h,B)['allowed'];assert not view(t,db,g,B)['allowed']
before=money(t,db);usage=op(g,A,None if t==old else 'first-show','translate');contract=req(t,db,b,'old-showing',usage);x=cmd(t,db,b,contract)
assert not x['duplicate'] and x['receipt']['rounding']==2 and delt(before,money(t,db))==[1,1,-3,1]
savedstate=st(t,db);rows=allrows(db);old_n=len(rows);scope=desk(t,db,b)['world']
if t==old:
 assert not seal(db) and x['receipt']['schema']==1
 assert savedstate==st(src,db) and allrows(db)==rows
 print(json.dumps(dict(migrated_legacy=len(rows),saved_wallets_identical=True,old_sale=x['receipt']['seq'])),flush=True)
t=src;assert desk(t,db,b)['world']==scope and cmd(t,db,b,contract)==dict(duplicate=True,receipt=x['receipt'])
assert allrows(db)==rows
uid='old-showing' if mode=='legacy' else 'first-show'
deny(t,db,b,req(t,db,b,'another-request',op(g,A,uid,'translate')))
deny(t,db,b,req(t,db,b,'new-missing-usage',op(g,A,None)))
run(t/'aiworld','run','--db',db,'--days',1)
assert desk(t,db,a)['minute']==now+1440 and not view(t,db,g,A)['allowed'] and view(t,db,h,B)['allowed']
before=money(t,db);receipt=sub(t,db,b,'pay-second',op(h,B))
assert receipt['rounding']==1 and delt(before,money(t,db))==[3,1,-5,1] and seal(db)
# Mature early data must remain readable after first new charge, and earlier usage must not repeat.
assert allrows(db)[:old_n]==rows;deny(t,db,b,req(t,db,b,'second-retry',op(h,B)))
mv=j(t/'fixture','move',db,a,fi['other_company']);changed=first==f and mv['employer']==fi['other_company'] and first!=mv['employer']
assert view(t,db,h,B)['title']==desk(t,db,a)['works'][0]['title']!=desk(t,db,c)['works'][0]['title']
# Exhaust team budget using a second valid licence sale. Paying the original refund must leave no partial movement.
allmoney=st(t,db)['balances'][str(c)];assert 0<allmoney<10**12
S=dict(operator=c,key='team-hall');tm=desk(t,db,a)['minute'];reserve=terms|dict(service=S,start=tm,end=tm+1440,price_minor=allmoney,author_bp=10000,team=[],publisher=None)
reg=sub(t,db,a,'aux-contract',dict(op='grant',terms=reserve))['seq'];dr=sub(t,db,c,'buy-one',op(reg,S,'aux-screen'))
assert st(t,db)['balances'][str(c)]==0
reason=deny(t,db,b,req(t,db,b,'no-funds',dict(op='refund',sale=receipt['seq'])))
assert 'insufficient' in reason
sub(t,db,c,'restore-budget',dict(op='refund',sale=dr['seq']));assert st(t,db)['balances'][str(c)]==allmoney
fork=D/'native-fork.db';restored=D/'restore.db';run(t/'aiworld','fork','--db',db,'--out',fork);backup(db,restored)
base=st(t,db);log=allrows(db)
for fil in (db,fork,restored):
 assert st(t,fil)==base and allrows(fil)==log
 if fil!=db:assert desk(t,fil,b)['world']!=scope
 for delta,sale,tag in [([-1,-1,3,-1],x['receipt'],'old'),([-3,-1,5,-1],receipt,'new')]:
  before=money(t,fil);q=req(t,fil,b,tag+'-refund',dict(op='refund',sale=sale['seq']));res=cmd(t,fil,b,q)
  assert not res['duplicate'] and delt(before,money(t,fil))==delta and res['receipt']['transfers']==[v|dict(minor=-v['minor']) for v in sale['transfers']]
  n=allrows(fil);assert cmd(t,fil,b,q)==dict(duplicate=True,receipt=res['receipt']) and allrows(fil)==n
  deny(t,fil,b,req(t,fil,b,tag+'-anotherrefund',dict(op='refund',sale=sale['seq'])))
 def ledger(i):
  scope=desk(t,fil,i)['world'];after=0;out=[]
  while True:
   page=cmd(t,fil,i,dict(mode='statement',world=scope,after=after,limit=1));out+=page['entries']
   if not page['more']:return out
   after=page['entries'][0]['seq']
 for i in [a,b,c]:
  v=ledger(i);assert sum(e['delta_minor'] for e in v)==0
 assert ledger(fi['other'])==[]
assert st(t,db)==st(t,fork)==st(t,restored)
print(json.dumps(dict(mode=mode,seed=seed,staged_employer=first,author_transfer=changed,author_employer_after=mv['employer'],original_title=view(t,db,h,B)['title'],mature_and_new_sales=[x['receipt']['seq'],receipt['seq']],state_replay_identical=True,rounding=[x['receipt']['rounding'],receipt['rounding']],budget_refusal=reason,team_budget=allmoney,final_records=sum(k=='licensing170' for _,_,k,_,_ in allrows(db)),test_directory=D.name),ensure_ascii=False))
