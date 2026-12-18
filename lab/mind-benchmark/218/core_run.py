"""Execute isolated typed commands, inspect journal directly and reopen via the original core."""
import hashlib,json,sqlite3,subprocess,tempfile,shutil,sys
from pathlib import Path
from contextlib import closing
def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def sha(b):return hashlib.sha256(b).hexdigest()
def req(v,m):
    if not v:raise ValueError(m)
def op(who,k,**args):return dict(who=who,op=dict(kind=k,**args))
def log(db,after=0):
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as c:
        return [(seq,t,json.loads(v)) for seq,t,v in c.execute('SELECT seq,t,payload FROM events WHERE seq>? ORDER BY seq',(after,))]
def compact(s):
    return {**s,'firms':[{**b,'products':[[p['id'],p['category'],p['price_minor']] for p in b['products']]} for b in s['firms']]}
def run(exe,pack,folder):
    def call(db,mode,data=None):
        p=subprocess.run([str(exe),str(pack),str(db),mode],input=canonical(data),capture_output=True,text=True,timeout=120)
        if p.returncode:raise ValueError(p.stderr[-1200:])
        return compact(json.loads(p.stdout))
    base=folder/'base.db';first=call(base,'init');base_hash=sha(base.read_bytes())
    out={}; index=0
    def fork(name):db=folder/(name+'.db');shutil.copyfile(base,db);out[name]=[];return db
    def step(db,label,cmd,expected=True):
        nonlocal index; index+=1
        before=call(db,'read');e0=log(db)[-1][0]
        after=call(db,'step',cmd);req(call(db,'read')==after,'state failed reopen')
        events=log(db,e0);aa=[(i,t,v) for i,t,v in events if v['type']=='action_resolved' and v['intent']=='scripted bench218']
        row=dict(label=label,command=cmd,before=before,after=after)
        if 'days' in cmd:
            wages=[{'seq':i,'time':t,'id':v['id'],'amount':v['amount_minor']} for i,t,v in events if v['type']=='payday']
            row.update(paydays=wages,event_count=len(events),first=events[0][0],last=events[-1][0])
        else:
            req(len(aa)==1,'missing or multiple journal action: '+label);i,t,v=aa[0];act=v['actions'][0]
            req(len(v['actions'])==1 and v['id']==cmd['who'] and act['primitive']['kind']==cmd['op']['kind'],'wrong action')
            req(act['ok'] is expected,f"{label}: {act['note']}");row.update(seq=i,time=t,resolved=act)
        out[db.stem].append(row)
        return after
    db=fork('same_amount_after_restart')
    step(db,'intended transfer',op(2,'transfer',to=1,amount_minor=12345))
    step(db,'resubmit without operation id',op(2,'transfer',to=1,amount_minor=12345))
    step(db,'insufficient funds',op(2,'transfer',to=1,amount_minor=999999999),False)
    for months in [6,24]:
        db=fork('loan'+str(months))
        step(db,'consumer loan',op(3,'borrow',amount_uah=1200.,months=months,purpose='desk'))
        step(db,'partial repayment',op(3,'repay',amount_uah=100.))
        step(db,'full early repayment',op(3,'repay',amount_uah=2000.))
        step(db,'nothing owed',op(3,'repay',amount_uah=100.),False)
    db=fork('firm')
    start=step(db,'open synthetic firm',op(1,'start_business',name='Paper Ledger',archetype='consulting',pitch='small study room',capital_uah=20000.))
    biz=start['firms'][0]['id']; leaf=start['coffee_leaf']
    step(db,'set terms',op(1,'seek_funding',business=biz,amount_uah=2000.,equity_pct=25.))
    step(db,'partner invests',op(2,'invest',business=biz,amount_uah=2000.))
    step(db,'no second investment without new offer',op(2,'invest',business=biz,amount_uah=2000.),False)
    products=start['firms'][0]['products']
    if leaf in [p[1] for p in products]:
        item=next(p[0] for p in products if p[1]==leaf)
        step(db,'set test price',op(1,'set_price',business=biz,product=str(item),price_uah=123.45))
    else:
        step(db,'set test price',op(1,'add_product',business=biz,name='Ledger coffee',category=leaf,price_uah=123.45,quality=.5))
    step(db,'buyer A',op(3,'buy',category='coffee_cafe',tier='standard',seller=biz))
    step(db,'buyer B same product',op(4,'buy',category='coffee_cafe',tier='standard',seller=biz))
    step(db,'minority cannot close',op(2,'close_business',business=biz),False)
    step(db,'owner closes',op(1,'close_business',business=biz))
    step(db,'closed firm',op(1,'close_business',business=biz),False)
    step(db,'no sale after closure',op(3,'buy',category='coffee_cafe',tier='standard',seller=biz),False)
    db=fork('payday_baseline')
    step(db,'one ordinary calendar month',dict(days=32))
    req(sha(base.read_bytes())==base_hash and call(base,'read')==first,'original modified')
    return {'currency':'UAH minor (kopiyka)','scope':'real core / synthetic commands / MockMind','seed':21821,'actions':index,'original_unchanged':True,'branches':out}
if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='bench218-') as d:
        print(canonical(run(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve(),Path(d))))
