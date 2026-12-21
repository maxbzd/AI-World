"""Quick same-seed comparison on untouched/idle games. Times are end-to-end CLI, not a population estimate."""
import argparse,hashlib,json,sqlite3,subprocess,tempfile,time
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('stock',type=Path);p.add_argument('candidate',type=Path);p.add_argument('seed',type=int);o=p.parse_args()
root=Path(__file__).resolve().parents[3]
def call(exe,*args):
    start=time.monotonic()
    v=subprocess.run([str(exe.resolve()),*map(str,args)],cwd=root,check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=120)
    return v.stdout,round(time.monotonic()-start,3)
def read(db):
    with sqlite3.connect(db) as c:return c.execute('select seq,t,kind,subject,payload from events order by seq').fetchall()
with tempfile.TemporaryDirectory(prefix='net161-cost-') as tmp:
    arms=['stock','untouched','on_without_profiles']
    if o.seed%2: arms.reverse()
    trace=None;out={}
    for arm in arms:
        db=Path(tmp)/(arm+'.db');exe=o.stock if arm=='stock' else o.candidate
        call(exe,'new','--db',db,'--seed',o.seed,'--residents',24)
        if arm=='on_without_profiles':
            h=json.loads(call(exe,'connections','--db',db,'--input','{"kind":"status"}')[0]);r={**{k:h[k] for k in ('scope','head','minute','rev')},'actor':0,'service':'tinder','id':'bench-switch','act':{'kind':'switch','on':True}}
            call(exe,'connections','--db',db,'--input',json.dumps({'kind':'apply','request':r}))
        _,elapsed=call(exe,'run','--db',db,'--days',7);rows=read(db)
        if trace is None:trace=rows
        assert rows==trace,arm
        out[arm]={'rows':len(rows),'seconds':elapsed}
    print(json.dumps({'seed':o.seed,'days':7,'population':24,'order':arms,'arms':out,'journal_sha256':hashlib.sha256(json.dumps(trace,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()}))
