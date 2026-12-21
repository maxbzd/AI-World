"""Black-box game tests. All people, journals and game choices are local fixtures."""
import argparse, concurrent.futures, hashlib, itertools, json, sqlite3, subprocess, tempfile, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
P=argparse.ArgumentParser()
P.add_argument("exe",type=Path); P.add_argument("--stock",type=Path); P.add_argument("--seed",type=int,default=161001)
args=P.parse_args(); EXE=str(args.exe.resolve())
def invoke(*words,check=True,exe=EXE):
    v=subprocess.run([exe,*map(str,words)],cwd=ROOT,capture_output=True,text=True,timeout=120)
    if check and v.returncode: raise AssertionError((words[0],v.stderr[-900:]))
    return v
def rows(db,sel,vals=()):
    with sqlite3.connect(db) as c: return c.execute(sel,vals).fetchall()
def born(db):
    return {r["id"]:r for (data,) in rows(db,"select payload from events where kind='born'") for r in [json.loads(data)]}
def journal(db): return rows(db,"select seq,t,kind,subject,payload from events order by seq")
def events_hash(db): return hashlib.sha256(json.dumps(journal(db),ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def rpc(db,input,ok=True):
    r=invoke("connections","--db",db,"--input",json.dumps(input),check=False)
    if ok: assert r.returncode==0,(input,r.stderr); return json.loads(r.stdout)
    assert r.returncode!=0,input;return r.stderr
def stat(db): return rpc(db,{"kind":"status"})
def view(db,a,s="tinder"): return rpc(db,{"kind":"view","actor":a,"service":s})["view"]
seq=itertools.count()
def request(db,a,s,act,**kw):
    h=stat(db)
    return {**{k:h[k] for k in ["scope","head","rev","minute"]},"id":"manual-"+str(next(seq)),"actor":a,"service":s,"act":{"kind":act,**kw}}
def apply(db,r,ok=True):return rpc(db,{"kind":"apply","request":r},ok)
def do(db,a,s,act,ok=True,**kw): return apply(db,request(db,a,s,act,**kw),ok)
def card(db,a,b,s='tinder'):
    return next((v for v in view(db,a,s)["cards"] if v["id"]==b),None)
def fixture(d,size=24,stock=None):
    invoke("new","--db",d,"--seed",args.seed,"--residents",size,**({"exe":stock} if stock else {}))
def group(db,n=2):
    ids=[v['id'] for v in stat(db)['actors']]; people=born(db)
    by={}
    for i in ids: by.setdefault(people[i].get('city') or 'kyiv',[]).append(i)
    return max(by.values(),key=len)[:n]
def meta(db,key,value):
    with sqlite3.connect(db) as c:
        c.execute('insert or replace into meta values(?,?)',(key,value))
def want(x): assert x
def check(db,metric):
    s='tinder'; pre=journal(db); st=stat(db); assert not st['on'] and st['rev']==0
    a,b=group(db); assert len({a,b})==2
    assert view(db,a)=={'profile':None,'cards':[]}
    do(db,a,s,'join',False,mode='friends',autonomous=False)
    do(db,0,s,'switch',on=True);do(db,a,s,'join',mode='friends',autonomous=False)
    assert card(db,a,b) is None
    for bad in (0,999999): do(db,bad,s,'join',False,mode='friends',autonomous=False)
    do(db,b,s,'join',mode='friends',autonomous=False)
    assert not view(db,a,'bumble')['cards']
    before=card(db,b,a)
    assert set(before)=={'id','name','connection'}
    r=request(db,a,s,'interest',peer=b)
    apply(db,r)
    assert card(db,b,a)==before and not card(db,a,b)['connection']['mutual']
    assert apply(db,r)['replayed']
    apply(db,{**r,"actor":b},False)
    for act in ('invite','attend'): do(db,b,s,act,False,peer=a)
    do(db,b,s,'interest',peer=a); assert card(db,a,b)['connection']['mutual']
    assert journal(db)==pre, "matching rewrote past or changed current relationship"
    do(db,b,s,'attend',False,peer=a)
    do(db,a,s,'invite',peer=b); do(db,a,s,'attend',False,peer=b)
    r=request(db,b,s,'attend',peer=a); prev=len(journal(db))
    # Independent processes, not an in-memory mock; BEGIN IMMEDIATE and revision checks.
    def worker(_):return invoke("connections","--db",db,"--input",json.dumps({'kind':'apply','request':r}),check=False)
    with concurrent.futures.ThreadPoolExecutor(2) as pool: results=list(pool.map(worker,range(2)))
    assert any(p.returncode==0 for p in results),[p.stderr for p in results]
    assert apply(db,r)['replayed']; ev=journal(db); assert ev[:prev]==pre and len(ev)==prev+1
    last=json.loads(ev[-1][-1]); assert last["type"]=="action_resolved" and last["id"]==b
    op=last["actions"][0];assert op["ok"] and op["primitive"]["type"]=="meet" and op["minutes"] in (75,120,145,190)
    assert all(d["type"]!="couple" for _,d in op["effects"])
    metric['manual']={'actor':b,'guest':a,'journal_delta':1,'minutes':op['minutes'],'fare_minor':-sum(d['amount'] for i,d in op['effects'] if i==b and d['type']=='cash'),'attended':any(i==a and d['type']=='relation' for i,d in op['effects']),'race_rc':[p.returncode for p in results]}
    do(db,a,s,'invite',peer=b); do(db,b,s,'attend',False,peer=a); assert journal(db)==ev
    f=db.with_name('fork.db'); invoke('fork','--db',db,'--out',f,'--reseed',str(args.seed+1))
    apply(f,r,False); assert card(f,a,b)['connection']['mutual']
    do(f,b,s,'leave');assert card(f,a,b) is None and card(db,a,b)
    do(f,b,s,'join',mode='friends',autonomous=False); assert not card(f,a,b)['connection']['interested']
    do(db,a,s,'end',peer=b)
    for service in (s,'bumble'):
        for i in (a,b):do(db,i,service,'join',mode='friends',autonomous=False)
        assert card(db,b,a,service) is None;do(db,b,service,'interest',False,peer=a)
    do(db,0,s,'switch',on=False);do(db,0,s,'switch',on=True)
    for i in (a,b):do(db,i,s,'join',mode='friends',autonomous=False)
    assert not card(db,a,b); assert journal(db)==ev
def other(db,metric):
    a,b=group(db);s='bumble';do(db,0,s,'switch',on=True)
    for i in (a,b):do(db,i,s,'join',mode='friends',autonomous=True)
    for i,j in ((a,b),(b,a)):do(db,i,s,'interest',peer=j)
    assert card(db,a,b,s)['connection']['can_invite'] and not card(db,b,a,s)['connection']['can_invite']
    do(db,b,s,'invite',False,peer=a);do(db,a,s,'invite',peer=b)
    # Changing mode revokes both interests, and the invitation, on this service.
    do(db,a,s,'join',mode='dating',autonomous=False)
    do(db,b,s,'attend',False,peer=a);do(db,a,s,'join',mode='friends',autonomous=False)
    assert not card(db,b,a,s)['connection']['interested']
    # Corrupt a copy of policy76 only in a negative fixture. It should stop new
    # interactions without preventing a resident from withdrawing.
    meta(db,'relationships.required','1');meta(db,'relationships.v1','{}')
    assert not view(db,b,s)['cards'];do(db,a,s,'interest',False,peer=b);do(db,b,s,'leave')
    do(db,0,s,'switch',on=False)
    meta(db,'relationships.v1',json.dumps(dict(frequency='Off',different_only=True,activities=False,express=False)))
    do(db,0,s,'switch',on=True);do(db,a,s,'join',False,mode='dating',autonomous=False)
    for i in (a,b):do(db,i,s,'join',mode='friends',autonomous=False)
    do(db,b,s,'decline',peer=a);assert card(db,a,b,s) is None
    metric['policy']='Off friends allowed; damaged policy hides cards but allows withdrawal'
def protected(db):
    for name,age,flags in [('GuardedFixture',27,[]),('YoungFixture',15,['--invented'])]:
        invoke('add-person','--db',db,'--name',name,'--age',age,'--sex','female',*flags)
    allr=born(db); ids={i for i,r in allr.items() if r['name'] in ('GuardedFixture','YoungFixture')}
    assert len(ids)==2 and not ids.intersection(r['id'] for r in stat(db)['actors'])
    for i in ids:
        rpc(db,{'kind':'view','actor':i,'service':'tinder'},False)
        do(db,i,'tinder','join',False,mode='friends',autonomous=False)
def autonomous(db,metric):
    s='tinder';do(db,0,s,'switch',on=True)
    chosen=group(db,5); assert len(chosen)>=2
    for i in chosen: do(db,i,s,'join',mode='friends',autonomous=True)
    before=stat(db)['rev'];invoke('run','--db',db,'--days',14)
    after=stat(db)['rev']; assert after>before,"no ordinary weekly choices"
    metric['autonomous']={'enrolled':len(chosen),'days':14,'private_transitions':after-before}
def main():
    with tempfile.TemporaryDirectory(prefix='net161-accept-') as tmp:
        p=Path(tmp); metric={'seed':args.seed}; t=time.monotonic()
        for name in ('main','bumble','auto','off'): fixture(p/(name+'.db'))
        check(p/'main.db',metric); other(p/'bumble.db',metric); protected(p/'bumble.db'); autonomous(p/'auto.db',metric)
        db=p/'off.db';do(db,0,'tinder','switch',on=False); invoke('run','--db',db,'--days',7)
        if args.stock:
            stock=str(args.stock.resolve()); ctrl=p/'stock.db'; fixture(ctrl,stock=stock);invoke('run','--db',ctrl,'--days',7,exe=stock)
            assert journal(db)==journal(ctrl);metric['off_stock_identical_events']=len(journal(ctrl))
        metric['off_digest']=events_hash(db);metric['elapsed_s']=round(time.monotonic()-t,2)
        print(json.dumps(metric,ensure_ascii=False))
if __name__=='__main__': main()
