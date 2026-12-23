"""Baseline-only native route; no model service, only a new temporary world."""
import argparse,hashlib,json,subprocess,tempfile
from pathlib import Path
from journey import facts,require
a=argparse.ArgumentParser();a.add_argument('--cli',type=Path,required=True);a.add_argument('--pack',type=Path,required=True);a.add_argument('--seed',type=int,required=True);v=a.parse_args()
with tempfile.TemporaryDirectory(prefix='baseline190-') as d:
    db=Path(d)/'world.db'
    def run(cmd,*args,success=True):
        x=subprocess.run([v.cli,cmd,'--pack',v.pack,'--db',db,*args],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        require((x.returncode==0)==success,cmd+' unexpected exit '+str(x.returncode))
    run('new','--residents','10','--seed',str(v.seed));before=facts(db)
    run('run','--mind','mock','--days','1');after=facts(db)
    require(after['minute']==before['minute']+1440 and after['events']>before['events'],'failed day')
    run('report','--sample','0');require(facts(db)==after,'report changed game')
    print(json.dumps(dict(seed=v.seed,binary_sha256=hashlib.sha256(v.cli.read_bytes()).hexdigest(),before=before,after=after,readback_identical=True)))

