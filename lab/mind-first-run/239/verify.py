"""End-to-end Linux process tests. All worlds are created here; never pass a user's database."""
import argparse, concurrent.futures, json, os, pathlib, sqlite3, subprocess, tempfile, threading, time
ROOT = pathlib.Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser(); p.add_argument('game',type=pathlib.Path); p.add_argument('probe218',type=pathlib.Path)
a=p.parse_args(); game=a.game.resolve(); probe=a.probe218.resolve(); pack=ROOT/'data/world/kyiv-2019'
checks=[]; observations=[]
def run(argv, *, fail=None, lose=False):
    r=subprocess.run(argv, text=True, capture_output=not lose, stdout=subprocess.DEVNULL if lose else None)
    if fail is None: assert r.returncode==0,(argv,r.returncode,r.stderr)
    else: assert r.returncode!=0 and fail in r.stderr,(r.returncode,r.stderr)
    return None if lose else r.stdout
def gamecmd(sub,db,*args,**kw): return run([game,sub,'--db',db,'--pack',pack,*args],**kw)
def init(db): run([probe,pack,db,'init'])
def get_scope(db): return gamecmd('transfer-scope',db).strip()
def send(db,sc,key,src=2,dst=1,amount=12345,**kw):
    v=gamecmd('transfer',db,'--scope',sc,'--intent',key,'--from',str(src),'--to',str(dst),
              '--amount-minor',str(amount),**kw)
    if v and not kw.get('fail'): return json.loads(v)
def state(db):
    p=json.loads(run([probe,pack,db,'read']))['people']
    with sqlite3.connect(db) as c: ev=c.execute("select count(*) from events where kind='action_resolved'").fetchone()[0]
    return (p[1]['cash'],p[0]['cash'],ev)
def move(s,amt,count=1): return (s[0]-amt,s[1]+amt,s[2]+count)
def check(name): checks.append(name)
def committed_without_ack(db, scope, intent):
    # Real child: fill its stdout pipe before launch. It cannot finish printing
    # a receipt. Observe the committed row independently, kill, reopen, redeliver.
    rd,wr=os.pipe()
    proc=None
    try:
        os.set_blocking(wr,False)
        try:
            while True: os.write(wr,b'x'*4096)
        except BlockingIOError: pass
        os.set_blocking(wr,True)
        proc=subprocess.Popen([game,'transfer','--db',db,'--pack',pack,'--scope',scope,'--intent',intent,
                               '--from','2','--to','1','--amount-minor','12345'],stdout=wr,stderr=subprocess.PIPE)
        deadline=time.monotonic()+25
        with sqlite3.connect(db) as c:
            while not c.execute("SELECT 1 FROM events WHERE ordinary_intent=?",(scope+':'+intent,)).fetchone():
                assert proc.poll() is None, proc.stderr.read().decode()
                if time.monotonic()>deadline: raise TimeoutError('commit not seen')
                time.sleep(.01)
        assert proc.poll() is None
        proc.kill(); assert proc.wait(timeout=5)<0
    finally:
        if proc and proc.poll() is None: proc.kill(); proc.wait()
        os.close(rd); os.close(wr)
def sql(db,cmd):
    with sqlite3.connect(db) as c: c.execute(cmd)
def parallel(db,scope,keys,amount):
    start=threading.Barrier(len(keys))
    def go(key): start.wait(); return send(db,scope,key,amount=amount)
    with concurrent.futures.ThreadPoolExecutor(len(keys)) as ex: return list(ex.map(go,keys))
with tempfile.TemporaryDirectory() as temp:
    db=pathlib.Path(temp)/'a.db'; other=db.with_name('other.db'); copy=db.with_name('fork.db')
    init(db); init(other); s=state(db); assert s==(9000000,9000000,0)
    sc=get_scope(db); assert sc==get_scope(db) and state(db)==s
    check('legacy world opt-in; stable scope and unchanged replay')
    committed_without_ack(db,sc,'lost'); assert state(db)==move(s,12345)
    r=send(db,sc,'lost'); assert r==send(db,sc,'lost') and r['result']['ok'] and state(db)==move(s,12345)
    with sqlite3.connect(db) as c:
        ev=json.loads(c.execute('select payload from events where seq=?',(r['event_seq'],)).fetchone()[0])
    assert ev['actions']==[r['result']] and ev['id']==2
    observations.append(['lost_response_retried',*state(db),r['event_seq']]);check('post-commit SIGKILL with blocked stdout, independent replay, exact original event/receipt')
    r2=send(db,sc,'separate'); assert r2['event_seq']!=r['event_seq'] and state(db)==move(s,24690,2)
    check('same arguments and time, two distinct confirmations')
    q=state(db)
    for changes in (dict(dst=3),dict(amount=200),dict(src=3)):
        send(db,sc,'lost',fail='intent conflict',**changes)
    for k in ('', 'invalid/key', 'a'*129): send(db,sc,k, fail='invalid intent ID')
    send(db,sc,'missing-actor',src=9999,fail='sender not living')
    assert state(db)==q; check('amount, recipient, sender conflicts; malformed IDs; absent sender')
    result=parallel(db,sc,['in-flight']*6,5678)
    assert all(v==result[0] for v in result) and state(db)==move(q,5678)
    check('six independent processes, one confirmation')
    q=state(db)
    sql(db,"CREATE TRIGGER test239_stop BEFORE UPDATE OF ordinary_intent ON events BEGIN SELECT RAISE(ABORT, 'intentional 239 precommit stop'); END")
    send(db,sc,'retry-after-rollback',fail='intentional 239 precommit stop')
    assert state(db)==q
    sql(db,'DROP TRIGGER test239_stop')
    assert send(db,sc,'retry-after-rollback')['result']['ok'] and state(db)==move(q,12345)
    check('failure after event append before commit: rollback then same-key retry')
    q=state(db); s2=state(other)
    send(other,sc,'lost',fail='not been prepared'); other_sc=get_scope(other)
    assert other_sc!=sc
    send(other,sc,'lost',fail='another world'); assert state(other)==s2 and state(db)==q
    assert send(other,other_sc,'lost')['result']['ok'] and state(other)==move(s2,12345)
    gamecmd('fork',db,'--out',copy); send(copy,sc,'lost',fail='another world')
    copy_sc=get_scope(copy); assert copy_sc!=sc and state(copy)==q
    assert send(copy,copy_sc,'lost')['result']['ok'] and state(copy)==move(q,12345)
    assert state(db)==q;check('world switch including same seed, key reused in independent world and file fork')
    q=state(db); cost=q[0]+100
    denial=send(db,sc,'poor',amount=cost); assert not denial['result']['ok'] and state(db)==move(q,0)
    assert send(db,sc,'fund',src=1,dst=2,amount=200)['result']['ok']
    now=state(db); assert now==move(q,-200,2) and send(db,sc,'poor',amount=cost)==denial and state(db)==now
    check('insufficient funds refusal remains final after top-up and reopen')
    amount=now[0]//2+1
    receipts=parallel(db,sc,['concurrent-a','concurrent-b'],amount)
    assert sorted(v['result']['ok'] for v in receipts)==[False,True] and state(db)==move(now,amount,2)
    check('different concurrent spends serialize before reading balances')
    q=state(db)
    for key,kwargs in [('self',dict(dst=2)),('zero',dict(amount=0)),('missing-recipient',dict(dst=9999))]:
        v=send(db,sc,key,**kwargs); assert not v['result']['ok'] and v==send(db,sc,key,**kwargs)
    assert state(db)==move(q,0,3)
    check('self, zero and missing recipient: terminal game refusals; no money changes')
    assert send(db,sc,'lost')==r
    observations.append(['final_sender_recipient_events',*state(db)])
    with sqlite3.connect(db) as c:
        rows=c.execute("select payload from events where ordinary_intent is not null order by seq").fetchall()
        deltas={1:0,2:0}
        for row in rows:
            for who,d in json.loads(row[0])['actions'][0]['effects']:
                if d['type']=='cash': deltas[who]+=d['amount']
        curr=state(db); assert curr==(s[0]+deltas[2],s[1]+deltas[1],len(rows))
    check('independent SQLite/event double-entry reconciliation vs two engine balances after reopen')
    # Corrupt ONLY this disposable fork's credited side of its own receipt.
    with sqlite3.connect(copy) as c:
        seq,raw=c.execute('select seq,payload from events where ordinary_intent=?',(copy_sc+':lost',)).fetchone()
        event=json.loads(raw)
        event['actions'][0]['effects']=[v for v in event['actions'][0]['effects'] if not(v[0]==1 and v[1]['type']=='cash')]
        c.execute('update events set payload=? where seq=?',(json.dumps(event),seq))
    send(copy,copy_sc,'lost',fail='unbalanced transfer receipt')
    check('corrupted single-sided receipt rejected instead of acknowledging success')
    many=db.with_name('limit.db'); init(many)
    with sqlite3.connect(many) as c:
        seq,raw=c.execute("select seq,payload from events where kind='born' and subject=1").fetchone()
        born=json.loads(raw); born['cash_minor']=2**63-2
        c.execute('update events set payload=? where seq=?',(json.dumps(born),seq))
    limit_sc=get_scope(many); before_overflow=state(many)
    send(many,limit_sc,'over',amount=2,fail='recipient balance overflow')
    assert state(many)==before_overflow
    check('recipient wallet overflow rejected without partial debit or panic')
print(json.dumps({'suite':'239 offline game CLI; synthetic worlds','checks':checks,'observations':observations,'cost_usd':0},indent=2))
