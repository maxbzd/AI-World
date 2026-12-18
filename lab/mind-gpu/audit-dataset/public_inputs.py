"""Project only open observation fields from pinned Git objects for this audit.
Requires an existing local Git object database. Does not fetch, read closed tests, or read any private key."""
import hashlib,json,subprocess,os,sys
from pathlib import Path
PINS={
'open203':('522d9169de703aadf66ebd86b2e2e42409e6036b','lab/mind-free/203/data/test.jsonl','53eb4dab97c07312cc31c3395237546885987637394cb47c048e193b212b940e','input'),
'open212':('45e4cb9fc1c4dc345bd98eec875961f9880f5393','lab/mind-benchmark/212/public.jsonl','409936dd9ded2381cbb2c98230b07afee36111f86c8611d48ba0fc8330d8af08','observation'),
'open245_extra':('e597c65354608040377906c98472b9a8d90c9756','lab/mind-first-run/245/load12-cards.jsonl','b1c7c14cb9641f6b8f1d0c6710e7405d4505584aaf288c1689536802bb3936ad','observation')}
def main():
 repo,out=map(Path,sys.argv[1:]);out.mkdir(exist_ok=False)
 for name,(rev,p,digest,key) in PINS.items():
  data=subprocess.check_output(['git','-C',str(repo),'cat-file','blob',rev+':'+p],env={**os.environ,'GIT_NO_LAZY_FETCH':'1','GIT_TERMINAL_PROMPT':'0'})
  if hashlib.sha256(data).hexdigest()!=digest:raise ValueError(name+' digest mismatch')
  with (out/(name+'.jsonl')).open('x',encoding='utf8') as f:
   for line in data.splitlines():
    value=json.loads(line)[key]
    if not isinstance(value,str) or not value:raise ValueError(name+' missing observation')
    f.write(json.dumps({'observation':value},ensure_ascii=False)+'\n')
if __name__=='__main__':main()
