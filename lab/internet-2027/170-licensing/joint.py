"""Real #127 owner flow then #167/#142/#170 in one SQLite world. Need exact git objects locally."""
import importlib.util,json,pathlib,sqlite3,subprocess,sys,tempfile
def main():
 if len(sys.argv)!=6:raise SystemExit('joint.py STOCK ARTISTS FIXTURE JOINT SEED')
 stock,artists,fixture,joint=map(lambda x:str(pathlib.Path(x).resolve()),sys.argv[1:5]);seed=int(sys.argv[5])
 with tempfile.TemporaryDirectory() as d:
  p=pathlib.Path(d);tool=p/'artists127.py';tool.write_bytes(subprocess.check_output(['git','show','71ebc24b43e5d9624f658c9ea8131d1643293245:lab/internet-2027/127-artists/probe.py']))
  spec=importlib.util.spec_from_file_location('pinned127',tool);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
  db=p/'synthetic.db';subprocess.run([stock,'new','--db',db,'--seed',str(seed),'--residents','24'],check=True,stdout=subprocess.DEVNULL)
  result,_=m.case(db,artists)
  if not result['releases']:raise RuntimeError(('no genuine #127 release',result.get('stop')))
  f=subprocess.check_output([fixture,'stage',db],text=True).strip()
  subprocess.run([joint,db,f],check=True)
if __name__=='__main__':main()
