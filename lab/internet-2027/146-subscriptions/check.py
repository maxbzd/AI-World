#!/usr/bin/env python3
"""Real local owner CLI end-to-end; only named synthetic setup events are fixtures.
No remote endpoint, credentials or payment system. Run from repository root."""
import argparse, concurrent.futures as cf, datetime as dt, hashlib, json, os, shutil, sqlite3, subprocess, tempfile, time
from pathlib import Path
from audit import audit
def run(*args, value=None, ok=True, env=None):
    p=subprocess.run(list(map(str,args)),input=None if value is None else json.dumps(value),text=True,capture_output=True,env=env)
    if ok: assert p.returncode==0,(args,p.stderr)
    else: assert p.returncode!=0,(args,p.stdout)
    return p.stdout if ok else p.stderr
def dump(rows): return json.dumps(rows,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
def minute(s):return (dt.date.fromisoformat(s)-dt.date(2019,1,1)).days*1440
def blob(db):
    with sqlite3.connect(db) as c: return list(c.execute('select seq,t,kind,subject,payload from events order by seq'))
def backup(src,dst):
    with sqlite3.connect(src) as a,sqlite3.connect(dst) as b:a.backup(b)
def setup(db, payload):
    # Synthetic scenario controls only; never insert a subscription or move clock here.
    with sqlite3.connect(db) as c:
        t=int(c.execute("select value from meta where key='now'").fetchone()[0])
        c.execute("insert into events(t,kind,subject,payload) values(?,?,?,?)",(t,payload["type"],payload.get("id"),json.dumps(payload,separators=(',',':'))))
def retag(s, **kw):return {**s,**kw}
def trial(root,seed,sim,desk,base=None):
    folder=root/str(seed);folder.mkdir();db=folder/'world.db';source=Path('data/world/kyiv-2019')
    pack=folder/'pack';shutil.copytree(source,pack)
    for f in ('migration.toml','start_cities.toml'):
        if (source.parent/f).exists(): shutil.copy(source.parent/f,pack/f)
    f=pack/'world.toml';f.write_text(f.read_text().replace('start = "2019-01-01"','start = "2019-12-30"'))
    def create(binary,db):run(binary,'new','--db',db,'--pack',pack,'--seed',seed,'--residents',8)
    def advance(d,date,binary=sim):run(binary,'run','--db',d,'--pack',pack,'--until',date,'--mind','mock')
    create(sim,db)
    unsupported=folder/'other-pack';shutil.copytree(pack,unsupported)
    uf=unsupported/'world.toml';uf.write_text(uf.read_text().replace('currency = "UAH"','currency = "USD"'))
    assert 'unsupported settlement currency' in run(desk,'--db',db,'--actor',1,'--pack',unsupported,ok=False)
    off=folder/'off.db';backup(db,off);control=folder/'control.db';create(base or sim,control)
    advance(off,'2020-01-06');advance(control,'2020-01-06',base or sim);assert blob(off)==blob(control)
    assert any(row[2]=='action_resolved' for row in blob(off)), 'empty activity control'
    env={**os.environ,'AIWORLD_SUBSCRIPTIONS':'1'}
    def view(actor,d=db):return json.loads(run(desk,'--db',d,'--pack',pack,'--actor',actor))
    def send(req,ok=True,d=db,actor=None,enabled=True):
        out=run(desk,'--db',d,'--pack',pack,'--actor',actor or req['actor'],'--apply',value=req,ok=ok,
           env=env if enabled else {**os.environ,'AIWORLD_SUBSCRIPTIONS':'0'})
        return json.loads(out) if ok else out
    k=0
    def r(actor,action,quote=0,d=db):
        nonlocal k;k+=1;v=view(actor,d)
        return dict(world_id=v['world_id'],request_id=f'case-{k}',expected_revision=v['revision'],expected_minute=v['minute'],actor=actor,quote_minor=quote,action=action)
    born=[json.loads(row[-1]) for row in blob(db) if row[2]=='born']
    ids=[b['id'] for b in sorted(born,key=lambda b:-b['born'])]
    buyer,seller,spouse,other=ids[:4]
    def effects(changes):setup(db,{'type':'effects','id':buyer,'cause':'synthetic scenario 146','effects':changes})
    def couple():effects([[buyer,{'type':'couple','with':spouse,'status':'married'}]])
    def cash(who,uah):setup(db,{'type':'god','targets':[who],'ops':[{'op':'set_cash','uah':uah}],'note':'synthetic scenario 146'})
    def make(actor,kind,quote=0,**extra):return send(r(actor,dict(kind=kind,**extra),quote))
    def seat(person):return view(person)['shared']
    def cur():return view(buyer)['calendar'][0]
    couple();cash(buyer,1000)
    def menu(text):
        m=subprocess.run([str(desk),'--db',str(db),'--pack',str(pack),'--actor',str(seller),'--manage'],input=text,text=True,capture_output=True,env=env)
        assert m.returncode==0,m.stderr
        return m.stdout
    current=blob(db);assert 'Отменено без записи.' in menu('offer club 100 200 3\nНЕТ\nexit\n');assert blob(db)==current
    op=r(seller,dict(kind='offer',service='media',single_minor=1234,family_minor=2345,trial_days=1))
    assert 'disabled' in send(op,False,enabled=False);offer=send(op)['event_ref']
    start=make(buyer,'start',offer=offer,tier='family');sid=start['event_ref'];assert start['amount_minor']==0 and cur()['authorized_next_minor']==0
    assert not seat(other) and not view(other)['calendar']
    assert 'cannot share' in send(r(buyer,dict(kind='invite',subscription=sid,person=other)),False)
    make(buyer,'invite',subscription=sid,person=spouse);assert seat(spouse)[0]['invited'] and not seat(spouse)[0]['access_now']
    make(spouse,'accept',subscription=sid);assert seat(spouse)[0]['access_now']
    effects([[buyer,{'type':'uncouple','with':spouse}]]);assert not seat(spouse);couple();assert not seat(spouse)
    make(buyer,'invite',subscription=sid,person=spouse);make(spouse,'accept',subscription=sid);make(spouse,'leave',subscription=sid);assert not seat(spouse)
    due=start['through'];assert due==minute('2019-12-31')
    make(buyer,'next',2345,subscription=sid,due=due,tier='family');assert cur()['authorized_next_minor']==2345
    make(buyer,'cancel',subscription=sid,due=due);assert cur()['access_now'] and cur()['authorized_next_minor']==0
    advance(db,'2019-12-31');assert not cur()['access_now']
    assert 'not authorized' in send(r(buyer,dict(kind='renew',subscription=sid,due=due),2345),False)
    make(buyer,'next',2345,subscription=sid,due=due,tier='family')
    pay=r(buyer,dict(kind='renew',subscription=sid,due=due),2345)
    copied=folder/'copied.db';backup(db,copied);assert 'wrong resident/world' in send(pay,False,copied)
    before=[view(w)['wallet_minor'] for w in (buyer,seller)]
    with sqlite3.connect(db) as c:c.execute("create trigger fail146 before insert on events when NEW.kind='subscription_v1' begin select raise(abort,'synthetic interruption'); end")
    assert 'synthetic interruption' in send(pay,False);assert before==[view(w)['wallet_minor'] for w in (buyer,seller)]
    with sqlite3.connect(db) as c:c.execute('drop trigger fail146')
    with cf.ThreadPoolExecutor(2) as pool: paid=list(pool.map(send,[pay,pay]))
    assert sorted(x['replayed'] for x in paid)==[False,True] and len(set(x['event_ref'] for x in paid))==1
    after=[view(w)['wallet_minor'] for w in (buyer,seller)];assert [a-b for a,b in zip(after,before)]==[-2345,2345]
    assert 'conflicting retry' in send(retag(pay,quote_minor=2344),False)
    assert 'old period' in send(r(buyer,pay['action'],2345),False)
    through=paid[0]['through'];assert through==minute('2020-01-31')
    # Same old handle may not override a different resident or changed conditions.
    assert 'wrong resident/world' in send(pay,False,actor=other)
    make(buyer,'next',1234,subscription=sid,due=through,tier='single')
    advance(db,'2020-01-31');cash(buyer,12.33);req=r(buyer,dict(kind='renew',subscription=sid,due=through),1234)
    assert 'insufficient funds' in send(req,False) and not cur()['access_now']
    cash(buyer,12.34);paid2=make(buyer,'renew',1234,subscription=sid,due=through)
    assert paid2['through']==minute('2020-02-29') and view(buyer)['wallet_minor']==0
    make(buyer,'next',1234,subscription=sid,due=paid2['through'],tier='single')
    advance(db,'2020-02-29');cash(buyer,12.34);paid3=make(buyer,'renew',1234,subscription=sid,due=paid2['through'])
    assert paid3['through']==minute('2020-03-31')
    # One calendar for all three distinct products. A second opening of the same trial is denied.
    for service in ('saas','club'):
        if service=='club':
            rendered=menu("offer club 100 200 3\nДА\nexit\n");assert "Квитанция №" in rendered
            oi=next(x['offer'] for x in view(seller)['offers'] if x['service']=='club')
        else:oi=make(seller,'offer',service=service,single_minor=100,family_minor=200,trial_days=3)['event_ref']
        make(buyer,'start',offer=oi,tier='single')
        assert 'already started' in send(r(buyer,dict(kind='start',offer=oi,tier='family')),False)
    v=view(buyer);assert {x['service'] for x in v['calendar']}=={'media','saas','club'}
    assert not view(other)['calendar']
    # Review 2: isolate stale seat and lapse on disposable fork. A missed full day
    # never retroactively bills the gap or revives an old invitation after payment.
    fork=folder/'late.db';backup(db,fork)
    native_fam=next(o['offer'] for o in v['offers'] if o['service']=='club')
    family_action=dict(kind='start',offer=native_fam,tier='family')
    shared_id=send(r(spouse,family_action,d=fork),d=fork)['event_ref']
    share_due=next(x for x in view(spouse,fork)['calendar'] if x['subscription']==shared_id)['through_exclusive']
    def fc(w,act,quote=0):return send(r(w,act,quote,d=fork),d=fork)
    # Reset only this fully synthetic fork relationship and funds for the independent calendar.
    setup(fork,{'type':'effects','id':buyer,'cause':'synthetic family checkpoint','effects':[[buyer,{'type':'couple','with':spouse,'status':'married'}]]})
    fc(spouse,dict(kind='invite',person=buyer,subscription=shared_id));fc(buyer,dict(kind='accept',subscription=shared_id))
    assert any(x['subscription']==shared_id and x['access_now'] for x in view(buyer,fork)['shared'])
    fc(spouse,dict(kind='next',subscription=shared_id,due=share_due,tier='family'),200)
    advance(fork,'2020-03-06')
    assert not any(x['subscription']==shared_id for x in view(buyer,fork)['shared'])
    setup(fork,{'type':'god','targets':[spouse],'ops':[{'op':'set_cash','uah':10.0}],'note':'controlled after lapse'})
    result=fc(spouse,dict(kind='renew',subscription=shared_id,due=share_due),200)
    assert result['through']==minute('2020-04-06') and not any(x['subscription']==shared_id for x in view(buyer,fork)['shared'])
    assert view(spouse,fork)['wallet_minor']==800
    rows=blob(db);assert [x['through_exclusive'] for x in v['calendar']]==sorted(x['through_exclusive'] for x in v['calendar'])
    begin=time.perf_counter();view(buyer);ms=1000*(time.perf_counter()-begin);assert blob(db)==rows
    bad=folder/'corrupt.db';backup(db,bad)
    with sqlite3.connect(bad) as c:
        seq=paid2['event_ref'];p=json.loads(c.execute('select payload from events where seq=?',(seq,)).fetchone()[0])
        p['record']['amount_minor']+=1;c.execute('update events set payload=? where seq=?',(json.dumps(p),seq))
    assert 'receipt differs' in run(desk,'--db',bad,'--pack',pack,'--actor',buyer,ok=False)
    # A valid-looking replacement of the final event is also rejected by the save watermark.
    altered=folder/'stripped.db';backup(db,altered)
    with sqlite3.connect(altered) as c:
        c.execute("update events set kind='god',subject=NULL,payload=? where seq=(select max(seq) from events)",(json.dumps({"type":"god","targets":[],"ops":[],"note":"benign-looking"}),))
    assert 'seal differs' in run(desk,'--db',altered,'--pack',pack,'--actor',buyer,ok=False)
    pr=[(n,t,json.loads(p)['record']) for n,t,kind,_,p in rows if kind=='subscription_v1']
    independent=audit(db);assert independent["paid_count"]==3 and independent["paid_minor"]==4813
    assert audit(fork)["paid_minor"]==5013
    signed=[(n,t,z['request']['action'],z['amount_minor'],z['recipient'],z['through']) for n,t,z in pr]
    return dict(seed=seed,residents=8,off_events=len(blob(off)),off_compared_to_exact_base=bool(base),records=len(rows),
        subscription_events=len(pr),real_transfers=len([z for _,_,z in pr if z['amount_minor']]),paid_minor=sum(z['amount_minor'] for _,_,z in pr),
        world_minutes=v['minute']-minute('2019-12-30'),checkout_world_minutes=0,inspect_ms=round(ms,2),world_bytes=db.stat().st_size,
        payer=buyer,recipient=seller,amount_minor=2345,prior=before,after=after,due=due,payment_seq=paid[0]['event_ref'],trace_digest=hashlib.sha256(dump(signed)).hexdigest())
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--bin',required=True,type=Path);ap.add_argument('--base',type=Path);ap.add_argument('--seeds',nargs='+',required=True,type=int)
    a=ap.parse_args()
    with tempfile.TemporaryDirectory() as d:
        for s in a.seeds:
            # Distinct process and storage location for every retry/holdout run.
            print(json.dumps(trial(Path(d),s,a.bin.resolve()/'aiworld',a.bin.resolve()/'subscriptions',a.base.resolve() if a.base else None)),flush=True)

