"""Prices and resident ids below are synthetic. Separate file per run; wall time is host-specific, not a gameplay statistic."""
import argparse,collections,hashlib,json,os,sqlite3,subprocess,tempfile,time
from pathlib import Path
import check as C
p=argparse.ArgumentParser();p.add_argument('--game',type=Path,required=True);p.add_argument('--stock',type=Path,required=True);q=p.parse_args();new=q.game.resolve();old=q.stock.resolve()
with tempfile.TemporaryDirectory(prefix='154-scale-') as tmp:
 root=Path(tmp)
 def measured(bin,*args):
  # Linux wait4 reports this child only, unlike cumulative RUSAGE_CHILDREN.
  before=time.perf_counter()
  with tempfile.TemporaryFile() as err, subprocess.Popen([str(bin),*map(str,args)],stdout=subprocess.DEVNULL,stderr=err) as child:
   _,status,ru=os.wait4(child.pid,0);child.returncode=os.waitstatus_to_exitcode(status)
   if child.returncode:err.seek(0);raise RuntimeError(err.read().decode('utf-8'))
  return {'sec':round(time.perf_counter()-before,4),'peak_kib':ru.ru_maxrss}
 for n in [24,500,1000]:
  db=root/f'new{n}.db';other=root/f'old{n}.db'
  C.ok(C.proc(old,'new','--db',db,'--seed',154031,'--residents',n));C.ok(C.proc(old,'fork','--db',db,'--out',other))
  if n==24:
   t0=measured(old,'run','--db',other,'--days',1,'--parallel',0,'--mind','mock');t1=measured(new,'run','--db',db,'--days',1,'--parallel',0,'--mind','mock')
   # SQL row payloads are compared in native order, with no normalization.
   assert C.digest(db)==C.digest(other);print(json.dumps(dict(case='disabled-one-day',n=n,events=C.digest(db)[0],stock=t0,new=t1)),flush=True)
  t0=measured(old,'report','--db',other,'--sample',0);t1=measured(new,'report','--db',db,'--sample',0)
  assert C.digest(db)==C.digest(other)
  a=C.roles(db)[1][0];mark=C.digest(db);v=measured(new,'ownership','--db',db,'--json',json.dumps(dict(method='view',actor=a)));assert C.digest(db)==mark
  print(json.dumps(dict(case='cold-report-and-read',n=n,events=mark[0],bytes=db.stat().st_size,stock_report=t0,new_report=t1,ownership_read=v)),flush=True)
