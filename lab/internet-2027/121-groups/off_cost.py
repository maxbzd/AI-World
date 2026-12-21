"""Paired OFF/control wall times; include start-up, pack load and same fresh journal; report every trial."""
import argparse,hashlib,json,sqlite3,statistics,subprocess,tempfile,time
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('candidate',type=Path);p.add_argument('stock',type=Path);p.add_argument('--out',type=Path);o=p.parse_args()
root=Path(__file__).resolve().parents[3]
def run(exe,args):
 t=time.perf_counter();r=subprocess.run([str(exe.resolve()),*map(str,args)],cwd=root,capture_output=True,timeout=180);assert not r.returncode,r.stderr;return time.perf_counter()-t
def digest(db):
 with sqlite3.connect(db) as c:lines=c.execute('select seq,t,kind,subject,payload from events order by seq').fetchall()
 return len(lines),hashlib.sha256(json.dumps(lines,ensure_ascii=False).encode()).hexdigest()
out=[]
with tempfile.TemporaryDirectory() as tmp:
 for n in (24,128):
  series=[]
  for i in range(3):
   seed=121061+i;d={};hashes={}
   for name,exe in ([('stock',o.stock),('candidate',o.candidate)] if i%2==0 else [('candidate',o.candidate),('stock',o.stock)]):
    db=Path(tmp)/f'{n}-{i}-{name}.db';run(exe,['new','--db',db,'--residents',n,'--seed',seed]);d[name]=round(run(exe,['run','--db',db,'--mind','mock','--days',14]),4);hashes[name]=digest(db)
   assert hashes['stock']==hashes['candidate'];series.append(dict(seed=seed,seconds=d,events=hashes['stock'][0],journal_sha256=hashes['stock'][1]))
  out.append(dict(residents=n,days=14,pairs=series,median_candidate_to_stock=round(statistics.median(x['seconds']['candidate']/x['seconds']['stock'] for x in series),3)))
v={'pairs':out,'interpretation':'Shared Linux host; three paired offline trials per size, alternating order. Descriptive wall times only, not a large-world guarantee.'};print(json.dumps(v))
if o.out:o.out.write_text(json.dumps(v,indent=2)+'\n')

