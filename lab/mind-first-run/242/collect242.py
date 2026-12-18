"""Export audited blobs from an already-populated local Git object store, no Git credential or Kaggle APIs."""
import hashlib,json,os,subprocess,sys
from pathlib import Path
from make242 import PINS
D=Path(__file__).resolve().parent
def sha(b):return hashlib.sha256(b).hexdigest()
def main(repo,dest):
    dest.mkdir(parents=False,exist_ok=False)
    manifest=json.loads((D/'manifest.json').read_bytes())
    for p,lock in manifest['sources'].items():
        lab,kind,n,*parts=p.split('/')
        b=subprocess.check_output(['git','-c','protocol.allow=never','-C',str(repo),'cat-file','blob',PINS[n]+':'+p],env={**{'PATH':os.defpath,'GIT_NO_LAZY_FETCH':'1','GIT_CONFIG_NOSYSTEM':'1','HOME':str(dest)}})
        if sha(b)!=lock['sha256'] or len(b)!=lock['bytes']:raise ValueError(p)
        f=dest/p;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(b)
if __name__=='__main__':main(Path(sys.argv[1]),Path(sys.argv[2]))
