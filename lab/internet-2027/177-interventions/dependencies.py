"""Only generated game saves; no fabricated dependency records. Optional build pins in README."""
import argparse, pathlib, tempfile, json, hashlib, subprocess, sqlite3
arg=argparse.ArgumentParser();arg.add_argument('current');arg.add_argument('catalog97');arg.add_argument('august155');arg.add_argument('out');a=arg.parse_args()
def run(exe,*args,expect=True):
    s=subprocess.run([exe,*map(str,args)],capture_output=True,text=True)
    if expect and s.returncode:raise RuntimeError((args,s.stderr[-500:]))
    return s
def sha(p):
    with open(p,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
r={'binary_sha256':{k:sha(v) for k,v in [('current',a.current),('97',a.catalog97),('155',a.august155)]}}
with tempfile.TemporaryDirectory(prefix='dep177-') as s:
    root=pathlib.Path(s);q=root/'rule';q.write_text(json.dumps(dict(service='public',open=False,city=None,days=30,fee_minor=0,ads=False,retention_days=21,recommendation_pct=100)))
    def cmd(db):return ('digital-fork','--db',db,'--rule',q)
    for mode in ['empty','modern']:
        db=root/(mode+'.db');run(a.catalog97,'new','--catalog',mode,'--db',db,'--seed',155031,'--residents',20)
        before=sha(db);v=json.loads(run(a.current,*cmd(db)).stdout);dst=root/mode
        run(a.current,*cmd(db),'--expected',v['token'],'--out-dir',dst);assert before==sha(db)
        c=sqlite3.connect((dst/'world.db').as_uri()+'?mode=ro',uri=True)
        stored=json.loads(c.execute("select value from meta where key='net97_catalog'").fetchone()[0]);c.close();assert stored=={'version':1,'mode':mode}
        run(a.current,'run','--db',dst/'world.db','--days',1,'--parallel',0,'--mind','mock');r[mode]={'from_97':True,'copied_catalog':stored,'source_unchanged':True,'read_only_observation':v['revision'],'new_fork_ran_days':1}
    db=root/'august-source.db';run(a.catalog97,'new','--catalog','modern','--db',db,'--seed',155031,'--residents',20)
    run(a.august155,'run','--db',db,'--days',10,'--parallel',0,'--mind','mock','--founding')
    before=sha(db);before_view=json.loads(run(a.august155,'founding','--db',db,'--json','{"method":"view","actor":1}').stdout)
    res=run(a.current,*cmd(db),expect=False);r['august']={'founding_visible_ids':[p['id'] for p in before_view['catalog']],'preview_accepted':res.returncode==0,'diagnostic':res.stderr.strip()[:350],'source_unchanged':before==sha(db)}
    assert before==sha(db) and res.returncode!=0 and "дополнительный игровой модуль" in res.stderr and r["august"]["founding_visible_ids"], r["august"]
pathlib.Path(a.out).write_text(json.dumps(r,ensure_ascii=False,indent=2)+'\n')
