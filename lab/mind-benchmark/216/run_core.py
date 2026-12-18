"""Invoke pinned core into five fresh synthetic databases. No saves accepted or reused."""
from pathlib import Path
import subprocess,sys,tempfile,json
from lab import core,enc
def run(binary,pack):
 with tempfile.TemporaryDirectory() as d:
  rows={}
  for k in ('project_yes','project_no','club_yes','club_no','life'):
   p=subprocess.run([binary,pack,str(Path(d)/(k+'.db')),k],capture_output=True,check=True,text=True,timeout=24)
   rows[k]=json.loads(p.stdout)
  core(rows);return rows
if __name__=='__main__':
 if len(sys.argv)!=3:raise SystemExit('run_core.py BIN PACK')
 print(enc(run(*sys.argv[1:])))
