"""Compare natural mock worlds using the native CLI; control is the same binary with the policy off."""
import argparse, hashlib, json, os, sqlite3, subprocess, tempfile, time
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('--game', type=Path, required=True);p.add_argument('--stock',type=Path);p.add_argument('--seeds',nargs='+',type=int,default=[169,16937,16991])
p.add_argument('--residents',type=int,default=24);p.add_argument('--days',type=int,default=35)
a=p.parse_args()
def run(root, seed, key, enabled, exe):
    db=root/(str(seed)+key+'.db');env=os.environ.copy();env.pop('AIWORLD_INSTITUTIONS',None)
    if enabled: env['AIWORLD_INSTITUTIONS']='open'
    def cli(*args): return subprocess.run([str(exe.resolve()),*args,'--db',str(db)],env=env,check=True,capture_output=True)
    cli('new','--residents',str(a.residents),'--seed',str(seed));t=time.monotonic();cli('run','--days',str(a.days));runtime=time.monotonic()-t
    with sqlite3.connect(db) as c: rows=c.execute('select seq,t,kind,subject,payload from events order by seq').fetchall()
    def digest(rows):return hashlib.sha256(json.dumps(rows,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    h=digest(rows);ops={};minutes=0;refused=0
    for rec in rows:
        for v in json.loads(rec[4]).get('actions',[]):
            op=v['primitive']
            if op.get('kind')=='society' and op.get('op')=='charter':
                if v['ok']:
                    k=op['change']['step'];ops[k]=ops.get(k,0)+1;minutes+=v['minutes']
                else:refused+=1
    cli('report','--sample','0')
    with sqlite3.connect(db) as c: assert h==digest(c.execute('select seq,t,kind,subject,payload from events order by seq').fetchall())
    return dict(seed=seed,variant=key,events=len(rows),journal=h,accepted=ops,refused=refused,minutes=minutes,run_seconds=round(runtime,3),db_bytes=db.stat().st_size)
with tempfile.TemporaryDirectory(prefix='aiworld-169-campaign-') as d:
    for s in a.seeds:
        variants=[run(Path(d),s,k,on,a.game) for k,on in [('off',False),('on',True),('repeat',True)]]
        if a.stock:
            control=run(Path(d),s,'stock',False,a.stock);assert control['journal']==variants[0]['journal'];variants.append(control)
        assert not variants[0]['accepted']; assert variants[1]['journal']==variants[2]['journal']
        for row in variants:print(json.dumps(row,sort_keys=True),flush=True)
