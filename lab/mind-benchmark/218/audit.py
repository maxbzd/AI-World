"""Synthetic reference contract and an independent, integer-only journal reconciler.
None of these contracts supplies a missing game primitive."""
import copy, json, sqlite3, sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier

class Violation(ValueError):
    def __init__(self,event,code):
        self.event,self.code=event,code
        super().__init__(f'{event}: {code}')
def need(x,event,code):
    if not x: raise Violation(event,code)
def integers(obj):
    return type(obj) is dict and all(type(k) is str and type(v) is int and abs(v)<=2**53-1 for k,v in obj.items())
# The expectations for each business transition are independent of the submitted postings.
BASE={'buyer':20000,'seller':5000,'fee':0,'buyer_units':0,'seller_units':1,
      'firm':8000,'employee':0,'payable':0,'receivable':0,'founder':0,'partner':0,'partner_bp':2500,'founder_bp':7500}
SPEC=[
 ('sale',0,{'buyer':-12345,'seller':12000,'fee':345,'buyer_units':1,'seller_units':-1}),
 ('refund',1,{'buyer':12345,'seller':-12000,'fee':-345,'buyer_units':-1,'seller_units':1}),
 ('wage_due',2,{'payable':6000,'receivable':6000}),
 ('day_before_payment',8,{}),
 ('late_pay',9,{'firm':-6000,'employee':6000,'payable':-6000,'receivable':-6000}),
 ('leave_operations',10,{}), # departure alone does not sell ownership
 ('close_firm',11,{'firm':-2000,'founder':1500,'partner':500})]
def fixture():
    # Hand-authored contract witnesses; journal not derived from the validator.
    s=dict(BASE); rows=[]
    def post(day,name,**legs):
        b=s.copy()
        for k,v in legs.items():s[k]+=v
        rows.append(dict(id=name,day=day,legs=legs,before=b,after=s.copy()))
    post(0,'sale',buyer=-12345,seller=12000,fee=345,buyer_units=1,seller_units=-1)
    post(1,'refund',buyer=12345,seller=-12000,fee=-345,buyer_units=-1,seller_units=1)
    post(2,'wage_due',payable=6000,receivable=6000)
    post(8,'day_before_payment');post(9,'late_pay',firm=-6000,employee=6000,payable=-6000,receivable=-6000)
    post(10,'leave_operations');post(11,'close_firm',firm=-2000,founder=1500,partner=500)
    return rows
def audit(rows):
    state=BASE.copy();seen=set()
    for n,(exp,day,entries) in enumerate(SPEC):
        need(n<len(rows),exp,'missing');r=rows[n];ident=r['id']
        need(ident not in seen,ident,'duplicate');seen.add(ident)
        need(ident==exp,exp,'identity');need(type(r['day']) is int and r['day']==day,exp,'clock')
        need(integers(r['legs']) and integers(r['before']) and integers(r['after']),exp,'integer')
        need(r['before']==state,exp,'prior');need(r['legs']==entries,exp,'postings')
        for k,x in entries.items():state[k]+=x
        need(state==r['after'],exp,'balance')
    need(len(rows)==len(SPEC),rows[-1]['id'],'surplus')
    return state
# Different operational reference: real competing transactions against one synthetic unit.
# No game server, credentials or remote service. A durable receipt and all postings share commit.
def setup(db):
    with closing(sqlite3.connect(db)) as c:
        c.executescript("""CREATE TABLE stock(q INTEGER NOT NULL CHECK(q>=0));INSERT INTO stock VALUES(1);
        CREATE TABLE wallets(id TEXT PRIMARY KEY, n INTEGER NOT NULL CHECK(n>=0));
        INSERT INTO wallets VALUES('A',20000),('B',20000),('shop',0),('service',0);
        CREATE TABLE receipts(k TEXT PRIMARY KEY,b TEXT NOT NULL,status TEXT NOT NULL);
        CREATE TABLE goods(b TEXT PRIMARY KEY, q INTEGER NOT NULL);INSERT INTO goods VALUES('A',0),('B',0);""")
def buy(db,b,k,crash=False):
    with closing(sqlite3.connect(db,timeout=5,isolation_level=None)) as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT b,status FROM receipts WHERE k=?',(k,)).fetchone()
        if row:need(row[0]==b,k,'receipt_owner');return row[1]
        won=c.execute('UPDATE stock SET q=q-1 WHERE q>0').rowcount==1
        if won:
            c.execute('UPDATE wallets SET n=n-12345 WHERE id=?',(b,))
            if crash:raise InterruptedError('intentional rollback')
            c.execute("UPDATE wallets SET n=n+12000 WHERE id='shop'")
            c.execute("UPDATE wallets SET n=n+345 WHERE id='service'")
            c.execute('UPDATE goods SET q=q+1 WHERE b=?',(b,))
        status='sold' if won else 'unavailable'
        c.execute('INSERT INTO receipts VALUES(?,?,?)',(k,b,status));c.commit();return status
def snapshot(db):
    with closing(sqlite3.connect(db)) as c:
        return (c.execute('SELECT q FROM stock').fetchone()[0],dict(c.execute('SELECT * FROM wallets')),dict(c.execute('SELECT * FROM goods')),list(c.execute('SELECT * FROM receipts ORDER BY k')))
def race(db):
    setup(db);base=snapshot(db)
    try:buy(db,'A','A-key',True)
    except InterruptedError:pass
    need(snapshot(db)==base,'cancel','rollback')
    gate=Barrier(2)
    def go(b):gate.wait(5);return buy(db,b,b+'-key')
    with ThreadPoolExecutor(2) as ex:res=list(ex.map(go,'AB'))
    need(sorted(res)==['sold','unavailable'],'rush','winner_count')
    winner='AB'[res.index('sold')];other=({'A','B'}-{winner}).pop()
    after=snapshot(db)
    need(buy(db,winner,winner+'-key')=='sold' and snapshot(db)==after,'retry','duplicate_effect')
    stock,w,g,rc=after
    need(stock==0 and len(rc)==2 and w[winner]==7655 and w[other]==20000 and w['shop']==12000 and w['service']==345 and g[winner]==1 and g[other]==0,'rush','balances')
    return {'scope':'synthetic SQLite contract only','contenders':2,'winners':1,'unavailable':1,'stock':stock,'winner_wallet':w[winner],'other_wallet':w[other],'seller':w['shop'],'service':w['service'],'rollback_precommit':True,'changes_after_repeat':0}
def mutations():
    source=fixture()
    for case,idx,edit,exp in [
        ('duplicate',1,lambda x:x.insert(1,copy.deepcopy(x[0])),('sale','duplicate')),
        ('missing_fee',0,lambda x:x[0]['legs'].pop('fee'),('sale','postings')),
        ('double_debt',2,lambda x:x[2]['legs'].update(payable=12000,receivable=12000),('wage_due','postings')),
        ('false_refund',1,lambda x:x[1]['after'].update(buyer=19999),('refund','balance')),
        ('missing_row',6,lambda x:x.pop(),('close_firm','missing')),
        ('early_salary',4,lambda x:x[4].update(day=4),('late_pay','clock')),
        ('boolean_cash',0,lambda x:x[0]['legs'].update(fee=True),('sale','integer')),
        ('prior_wrong',3,lambda x:x[3]['before'].update(payable=0),('day_before_payment','prior'))]:
        rows=copy.deepcopy(source);edit(rows)
        try:audit(rows)
        except Violation as e:
            need((e.event,e.code)==exp,'mutation',case);yield dict(test=case,first_event=e.event,cause=e.code);continue
        raise ValueError('mutant survived:'+case)
if __name__=='__main__':
    if sys.argv[1:] == ['negative']:
        rows=fixture();del rows[0]['legs']['fee']
        try:audit(rows)
        except Violation as e: print(e,file=sys.stderr);sys.exit(2)
        sys.exit(0)
    print(json.dumps(list(mutations()),indent=2));audit(fixture())
