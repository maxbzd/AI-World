"""Independent local auditor. All profiles and DBs are generated under TemporaryDirectory."""
import argparse, concurrent.futures as cf, hashlib, http.client, json, os, sqlite3, subprocess as sp, tempfile, threading, time
from contextlib import closing
from pathlib import Path
from copy import deepcopy

BASE='0c489d9a5208e2b533baa528bb492a052d0966ab'
FIX='40c128c9f56b36f2f0b097295c4b86c3638c445a'
TREE='1fd28ce5afa18c517e00271fdb395c5fe5ab79cd'
DESK='eaa11d08dfc8d720d1219d7a4319d592c604e6a3:lab/internet-2027/196-money/desktop.py'
PROBE='2fe314955f0405b5f81cbdafad201d9d32138780:lab/mind-benchmark/218/probe.rs'
def must(x,label):
    if not x: raise AssertionError(label)
def sha(data): return hashlib.sha256(data).hexdigest()
def enc(x): return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()
def run(cmd,**kw):return sp.run(list(map(str,cmd)),capture_output=True,text=True,timeout=40,**kw)
def git(root,*args):return sp.check_output(['git','-C',root,*args])
def rows(db):
    with closing(sqlite3.connect(Path(db).resolve().as_uri()+'?mode=ro',uri=True)) as c:
        return [[n,t,k,who,json.loads(p)] for n,t,k,who,p in c.execute('select seq,t,kind,subject,payload from events order by seq')]
def journal(db):return sha(enc(rows(db)))
def obs(db):
    rr=rows(db);return {'count':len(rr),'sha256':sha(enc(rr))}
def equal_cash(got,want):must(got==want,'wallet conservation: '+str((got,want)))
def money(s):return [p['cash'] for p in s['people']]
def guarantee(k,x):
    if k=='dead':must(x['blocked'] and x['n_before']==x['n_after'] and x['wallets_before']==x['wallets_after'],'dead:no new side effects')
    if k=='closure':must(sum(x['payouts'])==x['pool'] and x['payouts']==x['from_shares'] and x['after_till']==0,'closure:aggregate and apportionment')
    if k=='ordinary':must(x['wallets']==[-x['price'],x['price']] and x['receipts']==1 and x['seq']==x['recovered'] and x['replay_no_write'],'ordinary:single exact receipt')
    if k=='sale':must(x['buyer_net']==-x['gross'] and x['seller_net']==x['gross'] and x['others']==[0,0,0] and x['raw_sale']==x['gross'],'sale:buyer seller others')
    if k=='god':must(x['a_delta']==[2*x['amount'],0] and x['b_delta']==[0,0] and x['writes']==2 and x['foreign']==412 and x['ids']==2,'god:world and intention isolation')
def mutate(k,x,key,value):
    y=deepcopy(x);y[key]=value
    try:guarantee(k,y)
    except AssertionError as e:return str(e)
    raise AssertionError('mutation escaped: '+k)
def probe(exe,pack,db,mode,step=None):
    p=run([exe,pack,db,mode],input=json.dumps(step));p.check_returncode();return json.loads(p.stdout)
def accounting(root,pbin,tmp,base):
    pack=root/'data/world/kyiv-2019'; controls=json.loads(git(root,'show',FIX+':lab/mind-first-run/243/fixtures/commands.json'));out=[]
    for n in [1,2]:
        # One/2 sales @ 123.47. Odd pool plus even pool with a tied fractional remainder.
        seq=deepcopy(controls[:5]+controls[5:5+n]+controls[7:10]);seq[4]['op']['price_uah']=123.47
        db=tmp/f'accounts-{n}.sqlite'; last=probe(pbin,pack,db,'init'); wallets=money(last); treasury=0; share=None; close=None; sales=[]
        for c in seq:
            snap=probe(pbin,pack,db,'step',c); ev=rows(db)[-1][4];act,=ev['actions']
            must(act['primitive']['kind']==c['op']['kind'],'requested operation journaled')
            old=wallets.copy();old_till=treasury
            for who,d in act['effects']:
                typ=d['type']
                if typ=='cash':wallets[who-1]+=d['amount']
                if typ=='found_business':treasury+=d['capital_minor']
                if typ=='business_cash':treasury+=d['amount']
                if typ=='sale':treasury+=d['amount_minor']
                if typ=='stake':share=d['pct'];must(share==0.25 and who==2,'stake fixture')
                if typ=='close_biz':
                    must(share==.25 and who==1,'close owners')
                    numer=[3*treasury,treasury]; payout=[v//4 for v in numer]
                    for i in sorted(range(2),key=lambda j:(-(numer[j]%4),j))[:treasury-sum(payout)]:payout[i]+=1
                    observed=[p-o for p,o in zip(money(snap),old)]
                    close={'pool':treasury,'from_shares':payout,'payouts':observed[:2],'after_till':snap['firms'][0]['cash'],'extra_minor':sum(observed)-treasury,'journal_seq':rows(db)[-1][0]}
                    must(observed[2:]==[0,0],'nonowners unpaid')
                    wallets=[a+b for a,b in zip(wallets,observed)];treasury=0
            equal_cash(money(snap),wallets);must(snap['firms'][0]['cash']==treasury,'raw till vs game')
            if c['op']['kind']=='buy':
                gross=act['price']['minor'];who=c['who'];delta=[p-o for p,o in zip(money(snap),old)]
                sale={'gross':gross,'buyer_net':delta[who-1],'seller_net':treasury-old_till,'others':[v for i,v in enumerate(delta,1) if i!=who],'raw_sale':sum(d['amount_minor'] for _,d in act['effects'] if d['type']=='sale')}
                guarantee('sale',sale);sales.append(sale)
            last=snap
        must(probe(pbin,pack,db,'read')==last,'restart preserves wallets & till')
        if not base:guarantee('closure',close)
        out.append({'sales':sales,'closure':close,'journal':obs(db),'negative':{'sale':mutate('sale',sales[0],'seller_net',sales[0]['gross']-1),'closure':mutate('closure',{**close,'payouts':close['from_shares']},'after_till',1)}})
    return out
def legacy_and_dead(root,pbin,tmp,base):
    pack=root/'data/world/kyiv-2019';db=tmp/'bare.sqlite'
    start=probe(pbin,pack,db,'init')
    step={'who':1,'op':{'kind':'transfer','to':2,'amount_minor':173}}
    # Unkeyed deliberate deliveries, on both versions. These must NOT globally deduplicate.
    for _ in range(2): active=probe(pbin,pack,db,'step',step)
    active_delta=delta(money(active),money(start))
    must(active_delta==[-346,346,0,0],'ordinary unkeyed calls are distinct')
    # Synthetic event fixture, decoded by actual Sim::open_saved. Desktop kill also covered separately.
    with closing(sqlite3.connect(db)) as c:
        e={'type':'god','targets':[1],'ops':[{'op':'kill'}],'note':'fixture-247'}
        c.execute("insert into events(t,kind,subject,payload) values(0,'god',NULL,?)",(enc(e).decode(),));c.commit()
    before=obs(db);old=money(probe(pbin,pack,db,'read'))
    attempted=run([pbin,pack,db,'step'],input=json.dumps(step))
    after=obs(db);new=money(probe(pbin,pack,db,'read'))
    d={'blocked':attempted.returncode!=0,'n_before':before['count'],'n_after':after['count'],'wallets_before':old,'wallets_after':new}
    if not base:guarantee('dead',d)
    return {'legacy_active_delta':active_delta,'dead_check':d,'dead_wallet_delta':delta(new,old),'before':before,'after':after,'exit':attempted.returncode}
def req(app,path,body=None,view=None):
    with closing(http.client.HTTPConnection('127.0.0.1',app.port,timeout=20)) as c:
        h={'Content-Type':'application/json','X-AIWorld':'1'}
        if view:h['X-AIWorld-View']=view
        c.request('GET' if body is None else 'POST',path,None if body is None else enc(body),h)
        r=c.getresponse();b=r.read()
        try:data=json.loads(b)
        except ValueError:data=b.decode()
        return r.status,data,r.getheader('X-AIWorld-View')
def api(app,url,body=None,view=None):
    status,data,t=req(app,url,body,view);must(status==200,str((url,status,data))[:250]);return data,t
def snap(app):
    w,t=api(app,'/api/world')
    return w,t,[round(next(p['cash_uah'] for p in w['residents'] if p['id']==i)*100) for i in [1,2]]
def envgod(w,i,cmd):
    return {'confirmation':dict(w['god_context'],id=f'{i:032x}'),'command':cmd}
def godcmd(amount):return {'targets':[1],'ops':[{'op':'add_cash','uah':amount/100}],'note':'audit247 synthetic'}
def getdesk(root,tmp):
    blob=git(root,'show',DESK);must(git(root,'rev-parse',DESK).strip()==b'a5e541b7ed380be1496395bd2275098391968f8f','Desktop helper pin')
    d={'__file__':str(tmp/'helpers/196/desktop.py'),'__name__':'helpers196'}
    exec(compile(blob,DESK,'exec'),d);return d['Desktop']
def transfer(game,pack,db,scope,key,cents=173,to=2):
    return [game,'transfer','--db',db,'--pack',pack,'--scope',scope,'--intent',key,'--from',1,'--to',to,'--amount-minor',cents]
def scope(game,pack,db):
    p=run([game,'transfer-scope','--pack',pack,'--db',db]);p.check_returncode();return p.stdout.strip()
def delta(a,b):return [x-y for x,y in zip(a,b)]
def race(f):
    barrier=threading.Barrier(2)
    def once(): barrier.wait(timeout=5);return f()
    with cf.ThreadPoolExecutor(2) as ex:
        jobs=[ex.submit(once) for _ in range(2)]
        return [j.result() for j in jobs]
def kill_before_commit(cmd,db):
    # Temporary test fixture: delays tag completion inside SQLite's real transaction.
    with closing(sqlite3.connect(db)) as c:
        c.execute("""create trigger audit247_pause before update of ordinary_intent on events
        when NEW.ordinary_intent is not null begin
        select sum(n) from (with recursive ticks(n) as (values(1) union all select n+1 from ticks where n<100000000) select n from ticks); end""");c.commit()
    proc=sp.Popen(list(map(str,cmd)),stdout=sp.DEVNULL,stderr=sp.PIPE)
    try:
        with closing(sqlite3.connect(db,timeout=0)) as c:
            end=time.monotonic()+10
            while time.monotonic()<end:
                try:c.execute('BEGIN IMMEDIATE');c.rollback()
                except sqlite3.OperationalError as e:
                    if 'locked' not in str(e):raise
                    break
                time.sleep(.01)
            else:raise AssertionError('writer did not acquire transaction')
        time.sleep(.12);must(proc.poll() is None,'writer still active')
        proc.kill();proc.wait(5);must(proc.returncode==-9,'writer interrupted')
    finally:
        if proc.poll() is None:proc.kill();proc.wait()
        proc.stderr.close()
    with closing(sqlite3.connect(db)) as c:c.execute('drop trigger audit247_pause');c.commit()
    return proc.returncode
def desktop(root,exe,game,tmp,base):
    D=getdesk(root,tmp);app=D(exe,tmp/'desktop',root)
    pack=root/'data/world/kyiv-2019'
    with app:
        a=app.create(247109);b=app.copy(a);app.open(b);_,_,b0=snap(app);app.open(a);w,ta,a0=snap(app)
        cmd=godcmd(1351)
        if base:
            r=race(lambda:req(app,'/api/god',cmd));ss=[x[0] for x in r];must(ss==[200,200],'two baseline clients')
            _,_,value=snap(app);diff=delta(value,a0);app.open(b);_,_,v=snap(app);return {'same_command_delta':diff,'unchanged_b':v==b0,'rows_a':obs(app.db(a)),'transfer_scope_available':run([game,'transfer-scope','--help']).returncode==0}
        env=envgod(w,101,cmd);resp=race(lambda:req(app,'/api/god',env,ta))
        must(all(z[0]==200 for z in resp) and len({z[1]['seq'] for z in resp})==1 and sum(not z[1]['replayed'] for z in resp)==1,'concurrent god confirmation once')
        sa=resp[0][1]['seq'];app.open(b);foreign=req(app,'/api/god',env,ta)[0];_,_,b1=snap(app);app.open(a)
    with app:
        app.open(a);w,t,_=snap(app);rg,_=api(app,'/api/god',env,t);must(rg['seq']==sa and rg['replayed'],'god replay after restart')
        fresh=envgod(w,102,cmd);second,_=api(app,'/api/god',fresh,t);must(not second['replayed'] and second['seq']!=sa,'new god intent')
        _,_,aa=snap(app);rs=[r for r in rows(app.db(a)) if r[2]=='god']; ids={r[0] for r in rs};raw=sum(round(op['uah']*100) for r in rs for op in r[4]['ops'] if op['op']=='add_cash' and r[4]['targets']==[1])
        must(raw==aa[0]-a0[0],'god cash from raw rows')
        gg={'amount':1351,'a_delta':delta(aa,a0),'b_delta':delta(b1,b0),'writes':len(rs),'foreign':foreign,'ids':len(ids)};guarantee('god',gg)
    db=app.db(a);dbb=app.db(b);sc=scope(game,pack,db);scb=scope(game,pack,dbb);must(sc!=scb,'world scope')
    before=obs(db);b_before=obs(dbb);cmd=transfer(game,pack,db,sc,'lost-247')
    # First result thrown away deliberately. Recover historical outcome only after death/restart.
    sp.run(list(map(str,cmd)),stdout=sp.DEVNULL,stderr=sp.PIPE,check=True,timeout=20)
    rr=rows(db);n,t,k,subject,entry=rr[-1];must(entry['intent']=='ordinary_transfer_v1' and len(rr)==before['count']+1,'committed event')
    action,=entry['actions'];actual=[(i,d['amount']) for i,d in action['effects'] if d['type']=='cash'];must(actual==[(1,-173),(2,173)],'raw transfer cash')
    # Actual concurrent ordinary clients with a second, independently confirmed ID.
    cmd2=transfer(game,pack,db,sc,'race-247',211);rs=race(lambda:run(cmd2))
    must(all(p.returncode==0 for p in rs) and json.loads(rs[0].stdout)==json.loads(rs[1].stdout),'racing ordinary clients')
    must(len(rows(db))==before['count']+2,'racing clients append once')
    precrash=obs(db);killed=kill_before_commit(transfer(game,pack,db,sc,'no-commit'),db);must(obs(db)==precrash,'rollback removed partial row')
    with app:
        app.open(a);w,ta,v=snap(app);equal_cash(delta(v,aa),[-384,384])
        kill={'targets':[1],'ops':[{'op':'kill'}],'note':'synthetic boundary 247'}
        api(app,'/api/god',kill,ta)
        _,_,after_death=snap(app)
        # B must reject before, during, and after the UI switch. Both paths exist and were prepared.
        app.open(b);bad=run(transfer(game,pack,dbb,sc,'lost-247'));must(bad.returncode!=0 and 'another world' in bad.stderr.lower(),'mismatched B')
        _,_,bn=snap(app);equal_cash(bn,b0);app.open(a)
    after=obs(db);bad=run(transfer(game,pack,db,sc,'no-commit'));conf=run(transfer(game,pack,db,sc,'lost-247',174))
    must(bad.returncode!=0 and 'sender not living' in bad.stderr.lower(),'dead fresh sender')
    must(conf.returncode!=0 and 'intent conflict' in conf.stderr.lower(),'same ID with changed payload')
    p=run(cmd);p.check_returncode();receipt=json.loads(p.stdout);must(receipt['result']==action,'exact original result')
    bad_to=run(transfer(game,pack,db,sc,'lost-247',173,3));must(bad_to.returncode!=0 and 'intent conflict' in bad_to.stderr.lower(),'same ID changed recipient')
    must(obs(db)==after and obs(dbb)==b_before,'no new writes on history or refusal')
    with app:
        app.open(a);_,_,v=snap(app);aa1=obs(db)
    dd={'blocked':True,'n_before':after['count'],'n_after':aa1['count'],'wallets_before':after_death,'wallets_after':v};guarantee('dead',dd)
    jj=[r for r in rows(db) if r[2]=='action_resolved' and r[4].get('intent')=='ordinary_transfer_v1'];one=[r for r in jj if r[0]==n]
    oo={'price':173,'seq':n,'recovered':receipt['event_seq'],'wallets':list(map(lambda z:z[1],actual)),'receipts':len(one),'replay_no_write':after==aa1}
    guarantee('ordinary',oo)
    # Last operation on this disposable sacrificial profile: mutate 1 cent in a raw recorded
    # credit, preserve scope, ID, primitive and debit. Receipt retrieval must not certify it.
    with closing(sqlite3.connect(db)) as c:
        count=c.execute('select count(*) from events where ordinary_intent=?',(sc+':lost-247',)).fetchone()[0]
        must(count==1,'unique indexed event in raw journal')
        original=c.execute('select payload from events where seq=?',(n,)).fetchone()[0];broken=json.loads(original)
        credit,=[ef for who,ef in broken['actions'][0]['effects'] if who==2 and ef['type']=='cash']
        credit['amount']-=1;c.execute('update events set payload=? where seq=?',(enc(broken).decode(),n));c.commit()
    poisoned=obs(db);rp=run(cmd);must(rp.returncode!=0 and 'unbalanced transfer receipt' in rp.stderr.lower() and obs(db)==poisoned,'raw damaged credit must not replay')
    oo['raw_credit_mutation_exit']=rp.returncode;oo['changed_recipient_exit']=bad_to.returncode
    return {'god':gg,'ordinary':oo,'dead':dd,'racing_ordinary':{'clients':2,'cash_total_for_both_intents':delta(v,aa),'raw_rows':len(jj),'receipt_for_race':json.loads(rs[0].stdout)['event_seq']},'interrupt_signal_returncode':killed,'wrong_payload_exit':conf.returncode,'dead_unused_exit':bad.returncode,'journals':{'A':after,'B':b_before},'negative':{'god':mutate('god',gg,'b_delta',[1,0]),'ordinary':mutate('ordinary',oo,'receipts',2),'dead':mutate('dead',dd,'n_after',dd['n_after']+1)}}
def main():
    p=argparse.ArgumentParser()
    for o in ['root','exe','game','probe']:p.add_argument('--'+o,type=Path,required=True)
    p.add_argument('--base',action='store_true');a=p.parse_args()
    root=a.root.resolve();must(git(root,'rev-parse','HEAD').decode().strip()==(BASE if a.base else FIX),'source HEAD')
    if not a.base:must(git(root,'rev-parse','HEAD^{tree}').decode().strip()==TREE,'source tree')
    must(not git(root,'diff','HEAD','--','core','app','server','viewer','data','Cargo.lock'),'tracked product modified')
    with tempfile.TemporaryDirectory(prefix='aiw247-') as d:
        d=Path(d);result={'source':BASE if a.base else FIX,'binaries':{n:sha(getattr(a,n).read_bytes()) for n in ['exe','game','probe']},'legacy_and_dead':legacy_and_dead(root,a.probe,d,a.base),'accounts':accounting(root,a.probe,d,a.base),'desktop':desktop(root,a.exe,a.game,d,a.base),'probe_source':sha(git(root,'show',PROBE)),'desktop_helper':sha(git(root,'show',DESK))}
    print(json.dumps(result,indent=2,ensure_ascii=False,sort_keys=True))
if __name__=='__main__':main()
