"""Two unmodified copies of a stock save; no fixtures or side-channel writes to the DB."""
import argparse,hashlib,json,pathlib,shutil,sqlite3,subprocess,tempfile,time
p=argparse.ArgumentParser();p.add_argument('--stock',type=pathlib.Path,required=True);p.add_argument('--candidate',type=pathlib.Path,required=True);p.add_argument('--seed',type=int,default=16297);a=p.parse_args()
root=pathlib.Path(__file__).resolve().parents[3];stock=a.stock.resolve();candidate=a.candidate.resolve()
def digest(path):
 with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def run(bin,*args):
 start=time.perf_counter();subprocess.run([str(bin),*map(str,args)],cwd=root,check=True,stdout=subprocess.DEVNULL);return round((time.perf_counter()-start)*1000,3)
def snapshot(db):
 with sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True) as c:
  assert c.execute('pragma integrity_check').fetchone()==('ok',)
  rows=c.execute('select seq,t,kind,subject,payload from events order by seq').fetchall()
  return {'count':len(rows),'minute':int(c.execute("select value from meta where key='now'").fetchone()[0]),'civic':sum(k=='civic' for _,_,k,_,_ in rows),'events_sha256':hashlib.sha256(json.dumps(rows,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()}
with tempfile.TemporaryDirectory(prefix='civic162-off-') as d:
 d=pathlib.Path(d);base=d/'stock.db';game=d/'game.db'
 run(stock,'new','--db',base,'--seed',a.seed,'--residents',18);shutil.copyfile(base,game);before=snapshot(base);assert snapshot(game)==before
 receipts=[]
 for bin,db in [(stock,base),(candidate,game)]:
  ms=run(bin,'run','--db',db,'--mind','mock','--parallel',0,'--days',2); receipts.append((ms,snapshot(db)))
 assert receipts[0][1]==receipts[1][1] and receipts[0][1]['civic']==0 and receipts[0][1]['minute']==2880 and receipts[0][1]['count']>before['count']
 assert digest(stock)!=digest(candidate)
 print(json.dumps({'seed':a.seed,'residents':18,'stock_binary_sha256':digest(stock),'candidate_binary_sha256':digest(candidate),'before':before,'after':receipts[0][1],'stock_ms':receipts[0][0],'candidate_ms':receipts[1][0]}))
