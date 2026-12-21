import os,json,sys,hashlib,shutil,tempfile,subprocess,sqlite3
from pathlib import Path
from contextlib import closing
# Independent audit: a fresh directory, printed JSON, positional binary paths.
if len(sys.argv)!=5 or not __debug__:
    raise SystemExit('python independent_cli.py STOCK CANDIDATE BW REPO_ROOT (normal Python)')
base,cand,bw,root=map(lambda s: Path(s).resolve(),sys.argv[1:])
arms=[('stock',base,'0','0'),('J',cand,'0','1'),('OFF',cand,'0','0'),('PJ',cand,'1','1'),('P',cand,'1','0'),('BW',bw,'1','1')]
def exe(p,args,pe='0',j='0'):
    env={k:v for k,v in os.environ.items() if not k.startswith('AIWORLD_')}
    pr=subprocess.run([p,*args],cwd=root,env={**env,'AIWORLD_PROFILE180':pe,'AIWORLD_JUDGE180':j,'AIWORLD_PROFILE180_TIMINGS':'1'},capture_output=True,text=True,timeout=100,check=True)
    return [json.loads(l[len('PROFILE180 '):]) for l in pr.stderr.splitlines() if l.startswith('PROFILE180 ')]
def digest(f):
    with closing(sqlite3.connect(f.as_uri()+'?mode=ro',uri=True)) as con:
        assert con.execute('PRAGMA quick_check').fetchone()==('ok',)
        rows=con.execute('SELECT seq,t,kind,subject,payload FROM events ORDER BY seq').fetchall()
        now=int(con.execute("SELECT value FROM meta WHERE key='now'").fetchone()[0])
        assert [r[0] for r in rows]==list(range(1,len(rows)+1))
    ds=[r for r in rows if r[2] in ('action_resolved','reflected')]
    hf=lambda r:hashlib.sha256(json.dumps(r,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return [now,len(rows),len(ds),hf(rows),hf(ds)]
with tempfile.TemporaryDirectory(prefix='qa-180-') as td:
    d=Path(td); orig=d/'baseline.db';exe(base,['new','--db',orig,'--seed','180766','--residents','70'])
    comparison={}
    for n,bin,p,j in arms:
        db=d/(n+'.db');shutil.copyfile(orig,db)
        stats1=exe(bin,['run','--db',db,'--days','5','--parallel','5'],p,j);one=digest(db)
        stats2=exe(bin,['run','--db',db,'--days','4','--parallel','5'],p,j);two=digest(db)
        counts=[(q['prefetch']['calls'],q['judge']['calls'],q['judge_view']['calls']) for q in stats1+stats2]
        comparison[n]={'first':one,'restart':two,'counts':counts}
        assert one[0]==7200 and two[0]==12960 and two[2]>one[2]>0
    for n in comparison:
        assert all(comparison[n][k]==comparison['stock'][k] for k in ('first','restart'))
    for n in ('P','PJ','BW'):assert all(q[0]==0 for q in comparison[n]['counts'])
    for n in ('OFF','J'):assert all(q[0]>0 for q in comparison[n]['counts'])
    for zero,one in [('OFF','J'),('P','PJ')]:
        for x,y in zip(comparison[zero]['counts'],comparison[one]['counts']):
            assert x[1]==y[1] and x[2]>y[2]>0
    print(json.dumps(comparison))
