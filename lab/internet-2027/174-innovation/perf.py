"""Linux paired native sample; not a throughput benchmark or a memory guarantee."""
from pathlib import Path
import json,os,subprocess,sys,tempfile,time
cli=Path(sys.argv[1]).resolve()
base_env={k:v for k,v in os.environ.items() if not k.startswith("AIWORLD_")}
out=[]
with tempfile.TemporaryDirectory(prefix='net174-perf-') as d:
  for mode in ['off','tool']:
    db=Path(d)/(mode+'.sqlite')
    subprocess.run([str(cli),'new','--db',str(db),'--seed','17412','--residents','32'],env=base_env,stdout=subprocess.DEVNULL,check=True)
    p=subprocess.Popen([str(cli),'run','--db',str(db),'--days','112','--parallel','0','--mind','mock'],env={**base_env,'AIWORLD_INNOVATION':mode},stdout=subprocess.DEVNULL)
    started=time.monotonic()
    _,status,usage=os.wait4(p.pid,0);p.returncode=os.waitstatus_to_exitcode(status)
    if p.returncode: raise SystemExit(p.returncode)
    out.append(dict(mode=mode,seconds=round(time.monotonic()-started,3),max_rss_kib=usage.ru_maxrss,sqlite_bytes=db.stat().st_size))
print(json.dumps(out,indent=2))
