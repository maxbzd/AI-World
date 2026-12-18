"""Disposable synthetic R6 saves; drive the user's native CLI as separate processes."""
import argparse, concurrent.futures, copy, hashlib, json, os, pathlib, sqlite3, subprocess, tempfile, time

def run(*a, fail=False):
    t=time.monotonic_ns()
    p=subprocess.run([str(x) for x in a],capture_output=True,text=True)
    if (p.returncode!=0)!=fail: raise AssertionError((a[:3],p.returncode,p.stdout[-260:],p.stderr[-650:]))
    return p.stdout.strip(),(time.monotonic_ns()-t)//1000000

def week_profile(binary,db):
    # wait4 returns usage for precisely this R6 process (KiB on the Linux acceptance host).
    t=time.monotonic_ns()
    with tempfile.TemporaryFile() as err,subprocess.Popen([str(binary),'run','--db',str(db),'--days','7'],stdout=subprocess.DEVNULL,stderr=err) as p:
        _,status,r=os.wait4(p.pid,0);p.returncode=os.waitstatus_to_exitcode(status)
        if p.returncode:err.seek(0);raise AssertionError(err.read()[-800:])
    return (time.monotonic_ns()-t)//1000000,r.ru_maxrss

def backup(src,dst):
    with sqlite3.connect(src) as a, sqlite3.connect(dst) as b:a.backup(b)
def rows(db):
    with sqlite3.connect(db) as c:return [(t,k,s,json.loads(v)) for t,k,s,v in c.execute('select t,kind,subject,payload from events order by seq')]
def canon(rr):
    o=copy.deepcopy(rr)
    for _,k,_,v in o:
        if k=='licensing170':
            r=v['record'];r['input']['world']='<this synthetic file>';r.pop('checksum')
    return o

class Owner:
    def __init__(self,bin,db):self.bin,self.db=bin,db
    def call(self,actor,mode,fail=False):
        x,_=run(self.bin,'licensing','--db',self.db,'--actor',actor,'--enable','--json',json.dumps(mode),fail=fail)
        return json.loads(x) if not fail else None
    def desk(self,actor):return self.call(actor,{'mode':'desk'})
    def req(self,actor,key,op):
        d=self.desk(actor)
        return dict(mode='submit',request=dict(world=d['world'],expected=d['revision'],minute=d['minute'],key=key,op=op))
    def submit(self,actor,key,op):return self.call(actor,self.req(actor,key,op))['receipt']
    def view(self,actor,g,sv,right='show',world=None):return self.call(actor,dict(mode='view',world=world or self.desk(actor)['world'],grant=g,service=sv,right=right))

def metrics(rr):
    ok=meet=leisure=0
    for _,k,_,e in rr:
        if k=='action_resolved':
            for a in e['actions']:
                if not a['ok']:continue
                ok+=1
                p=a.get('primitive') or a.get('prim') or {}
                if p.get('kind')=='meet':meet+=1
                if (p.get('kind')=='leisure' or p.get('kind')=='spend_time' and p.get('activity') in ('rest','leisure','hang_out','hobby')): leisure+=a.get('minutes',0)
    return dict(events=len(rr),ok=ok,meet=meet,leisure_minutes=leisure)

def flow(bin,fix,db,f,damage=False):
    a,b,c,d,e=[f[k] for k in ('author','operator','team','publisher_owner','other')]
    firm,other=f['publisher'],f['other_company']
    o=Owner(bin,db);pre=rows(db)
    run(bin,'licensing','--db',db,'--actor',a,'--json','{"mode":"init"}',fail=True)
    assert rows(db)==pre
    scope=o.call(a,{'mode':'init'})['world'];initial=o.desk(a);now=initial['minute']
    A=dict(operator=b,key='port');B=dict(operator=b,key='shelf')
    G=dict(work=1,service=A,rights=['show','translate'],start=now,end=now+1440,price_minor=12345,author_bp=5000,team=[dict(resident=c,bp=3333)],publisher=dict(account={'company':firm},bp=1667))
    seq=lambda : len(rows(db))
    def reject(who,op):
        n=seq();o.call(who,o.req(who,'refusal-'+str(n),op),True);assert seq()==n
    reject(b,dict(op='grant',terms=G)) # this operator cannot grant rights from somebody else's desk
    for override in [dict(author_bp=4999),dict(start=now-1),dict(end=now),dict(work=0),dict(rights=['show','show']),dict(price_minor=-1),dict(service=dict(operator=b,key=''))]:
        reject(a,dict(op='grant',terms=G|override))
    reject(a,dict(op='grant',terms=G|dict(source=dict(world='joint',id=7,version=1,stamp='signed')))) # missing external source must deny
    g=o.submit(a,'permit-a',dict(op='grant',terms=G))['seq']
    reject(a,dict(op='grant',terms=G));h=o.submit(a,'permit-b',dict(op='grant',terms=G|dict(service=B,end=now+75*1440,rights=['show','adapt','distribute'])))['seq']
    comparison={'n':0,'published_only_false':0,'global_right_false':0,'scoped_false':0}
    def compare(active):
        # Same title, author, viewer and tick; competing policies differ ONLY by which contract dimensions they retain.
        for label,idx,svc in [('A',g,A),('B',h,B)]:
            for right in ('show','translate','adapt','distribute'):
                truth=right in active[label]
                actual=o.view(b,idx,svc,right,scope)['allowed']
                comparison['n']+=1;comparison['published_only_false']+=int(not truth)
                comparison['global_right_false']+=int((right in active['A']|active['B'])!=truth)
                comparison['scoped_false']+=int(actual!=truth);assert actual==truth
    compare({'A':{'show','translate'},'B':{'show','adapt','distribute'}})
    assert o.view(b,g,A)['allowed'] and o.view(b,h,B)['allowed'] and not o.view(b,g,B)['allowed']
    assert o.view(b,g,A,'translate')['allowed'] and not o.view(b,g,A,'adapt')['allowed']
    assert o.view(b,h,B,'distribute')['allowed'] and not o.view(b,h,B,'translate')['allowed']
    assert o.view(e,g,A)=={'allowed':False}
    assert o.desk(e)['grants']==[] and o.desk(c)['works'][0]['id']==1 # other author same local number
    rejection=dict(mode='view',world='foreign',grant=g,service=A,right='show');o.call(b,rejection,True)
    reject(b,dict(op='use',usage='incidental',grant=g,service=B,right='show'))
    reject(b,dict(op='use',usage='incidental',grant=g,service=A,right='adapt'))
    reject(e,dict(op='use',usage='incidental',grant=g,service=A,right='show'));reject(e,dict(op='revoke',grant=g))
    state=lambda:json.loads(run(fix,'state',db)[0])
    before=state();purchase=o.req(b,'use-a',dict(op='use',usage='screening-42',grant=g,service=A,right='show'))
    with concurrent.futures.ThreadPoolExecutor(2) as pool: twins=list(pool.map(lambda _:o.call(b,purchase),range(2)))
    assert sorted(x['duplicate'] for x in twins)==[False,True] and twins[0]['receipt']==twins[1]['receipt']
    sale=twins[0]['receipt'];after=state()
    reject(b,purchase['request']['op']) # second transport key, same physical use, no duplicate sale
    statement=lambda who,after,limit:o.call(who,dict(mode='statement',world=scope,after=after,limit=limit))
    assert statement(b,0,5)['entries'][0]['delta_minor']==-12345 and statement(a,0,1)['entries'][0]['delta_minor']==6172
    assert statement(e,0,5)['entries']==[]
    delta=[after['balances'][str(id)]-before['balances'][str(id)] for id in (b,a,c)]
    delta.append(after['firms'][str(firm)]-before['firms'][str(firm)])
    assert delta==[-12345,6172,4115,2058] and sum(delta)==0 and sale['rounding']==2
    bad=copy.deepcopy(purchase);bad['request']['op']['right']='translate';o.call(b,bad,True)
    reject(e,dict(op='refund',sale=sale['seq']));reject(b,dict(op='refund',sale=g))
    force=0
    if damage:
        with tempfile.TemporaryDirectory() as td:
            for case in ('wallet','t','subject','kind','seq','key','shares','foreign','truncation','seal','replaced','nonce'):
                q=pathlib.Path(td)/(case+'.db');backup(db,q)
                with sqlite3.connect(q) as conn:
                    idx=sale['seq'];v=json.loads(conn.execute('select payload from events where seq=?',(idx,)).fetchone()[0])
                    if case=='wallet':v['record']['transfers'][1]['minor']+=1
                    elif case=='t':conn.execute('update events set t=t+1 where seq=?',(idx,))
                    elif case=='subject':conn.execute('update events set subject=1 where seq=?',(idx,))
                    elif case=='kind':conn.execute("update events set kind='effects' where seq=?",(idx,))
                    elif case=='seq':v['record']['seq']+=1
                    elif case=='key':v['record']['input']['key']='another-key'
                    elif case=='shares':v['record']['rounding']=0
                    elif case=='foreign':v['record']['input']['world']='other'
                    elif case=='seal':conn.execute("delete from meta where key='licensing170-seal'")
                    elif case=='nonce':conn.execute("update meta set value=lower(hex(randomblob(16))) where key='licensing170-instance'")
                    elif case=='replaced':
                        v={'type':'effects','id':a,'cause':'ordinary','effects':[]};conn.execute("update events set kind='effects',subject=? where seq=?",(a,idx))
                    elif case=='truncation':conn.execute('delete from events where seq=?',(idx,))
                    conn.execute('update events set payload=? where seq=?',(json.dumps(v),idx))
                Owner(bin,q).call(b,{'mode':'desk'},True);force+=1
            q=pathlib.Path(td)/'fork.db';backup(db,q);otherdesk=Owner(bin,q)
            otherdesk.call(b,purchase,True);otherdesk.call(b,dict(mode='view',world=scope,grant=g,service=A,right='show'),True)
            assert otherdesk.desk(b)['world']!=scope
            assert json.loads(run(fix,'stale',q,b,sale['seq'])[0])['stale_writes_rejected']==3
    # Test aborted commit using a TEMPORARY synthetic DB clone, not public or primary user data.
    with tempfile.TemporaryDirectory() as td:
        q=pathlib.Path(td)/'abort.db';backup(db,q);new=Owner(bin,q);re=new.req(b,'crash',dict(op='refund',sale=sale['seq']))
        with sqlite3.connect(q) as con:con.execute("create trigger injected_abort before insert on events when new.kind='licensing170' begin select raise(abort,'fault injection'); end")
        old=json.loads(run(fix,'state',q)[0]);new.call(b,re,True)
        assert old==json.loads(run(fix,'state',q)[0])
        with sqlite3.connect(q) as con:con.execute('drop trigger injected_abort')
        assert new.call(b,re)['duplicate'] is False and new.call(b,re)['duplicate']
    # Control uses genuine R6 elapsed minutes; no direct SQL clock mutation.
    run(bin,'run','--db',db,'--days',1)
    compare({'A':set(),'B':{'show','adapt','distribute'}})
    assert o.desk(a)['minute']==now+1440 and o.view(b,g,A)=={'allowed':False} and o.view(b,h,B)['allowed']
    reject(b,dict(op='use',usage='incidental',grant=g,service=A,right='show'))
    # For a fresh invocation equality of the accepted receipt, not a new grant/charge after expiry.
    assert o.call(b,purchase)['duplicate']
    before=state();ref=o.submit(b,'refund-a',dict(op='refund',sale=sale['seq']));after=state()
    assert [x['minor'] for x in ref['transfers']]==[-x['minor'] for x in sale['transfers']]
    assert [after['balances'][str(id)]-before['balances'][str(id)] for id in (b,a,c)]+[after['firms'][str(firm)]-before['firms'][str(firm)]]==[-x for x in delta]
    reject(b,dict(op='refund',sale=sale['seq']))
    assert statement(b,0,1)['more'] and statement(b,sale['seq'],1)['entries'][0]['delta_minor']==12345
    moved=json.loads(run(fix,'move',db,a,other)[0]);assert moved['employer']==state()['employers'][str(a)]; genuine_move=bool(f['first_hire'] and moved['accepted'] and moved['employer']==other)
    assert o.view(b,h,B)['title']=='Фонарщики вымышленного порта'
    later=o.submit(b,'distribution-b',dict(op='use',usage='incidental',grant=h,service=B,right='distribute'))
    assert later['transfers']==sale['transfers'] and o.desk(a)['grants'][0]['author']==a
    o.submit(a,'revoke-b',dict(op='revoke',grant=h))
    compare({'A':set(),'B':set()})
    assert o.view(b,h,B)=={'allowed':False};reject(b,dict(op='use',usage='incidental',grant=h,service=B,right='show'))
    return dict(policy_comparison=comparison,wallet_delta=delta,rounding=sale['rounding'],corruption_rejected=force,native_licensing=len([x for x in rows(db) if x[1]=='licensing170']),sale=sale['seq'],refund=ref['seq'],new_employer=moved['employer'],genuine_change=genuine_move)

def campaign(opts,seed):
    with tempfile.TemporaryDirectory() as td:
        d=pathlib.Path(td);raw=d/'raw.db';run(opts.stock,'new','--db',raw,'--seed',seed,'--residents',16)
        out=[];baseline_ms=[]
        for label,exe in [('base',opts.stock),('aa',opts.stock),('off',opts.bin)]:
            db=d/(label+'.db');backup(raw,db);_,ms=run(exe,'run','--db',db,'--days',14);out.append(rows(db));baseline_ms.append(ms)
        assert out[0]==out[1]==out[2]
        natural=metrics(out[0]);staged=d/'off.db';f=json.loads(run(opts.fixture,'stage',staged)[0]);neutral=d/'matched-control.db';backup(staged,neutral)
        run(opts.bin,'run','--db',neutral,'--days',1);run(opts.fixture,'move',neutral,f['author'],f['other_company'])
        ctlms,ctlrss=week_profile(opts.bin,neutral);control=metrics(rows(neutral))
        runs=[];outputs=[]
        for i in range(2):
            db=d/('active'+str(i)+'.db');backup(staged,db);t=time.monotonic();r=flow(opts.bin,opts.fixture,db,f,damage=i==0);r['workflow_ms']=round((time.monotonic()-t)*1000)
            ms,rss=week_profile(opts.bin,db);r['week_ms']=ms;r['week_peak_kib']=rss;r['active']=metrics(rows(db));r['size']=db.stat().st_size;runs.append(r);outputs.append(canon(rows(db)))
        assert outputs[0]==outputs[1]
        return dict(seed=seed,natural=natural,base_aa_off_ms=baseline_ms,control=control,control_week_ms=ctlms,control_peak_kib=ctlrss,control_size=neutral.stat().st_size,repeated=True,fixture=f,active=runs)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--bin',type=pathlib.Path,required=True);ap.add_argument('--stock',type=pathlib.Path,required=True);ap.add_argument('--fixture',type=pathlib.Path,required=True);ap.add_argument('seeds',type=int,nargs='+');o=ap.parse_args()
    o.bin=o.bin.resolve();o.stock=o.stock.resolve();o.fixture=o.fixture.resolve()
    for seed in o.seeds:print(json.dumps(campaign(o,seed),ensure_ascii=False),flush=True)
