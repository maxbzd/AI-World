"""Assemble exact pinned *core* modules into an unused temporary copy. No branch updates or merges."""
import pathlib,subprocess,shutil,sys,tempfile
P=pathlib.Path;root=P.cwd();out=P(sys.argv[1]).resolve();base='5f3e190d7498f94ad6a0635a7e2181822f46b224'
pins=['71ebc24b43e5d9624f658c9ea8131d1643293245','621075a75045b7c4e18a3e5f7737c296ef1c34c4','ab05e8ee95c6d2c02c36817fbe5a4a7e317ca353']
def git(*args,input=None,allow=0):
 p=subprocess.run(['git',*args],input=input,stdout=subprocess.PIPE,stderr=subprocess.PIPE);assert 0<=p.returncode<=allow,(args,p.stderr);return p.stdout
if out.exists():raise SystemExit('Choose an unused temporary path')
out.mkdir(parents=True)
for item in ['core','data','app','server','lab','Cargo.lock','Cargo.toml','providers.toml']:
 src=root/item
 if src.is_dir():shutil.copytree(src,out/item)
 else:shutil.copy2(src,out/item)
allfiles={}
for sha in pins:
 names=git('diff','--name-status',base,sha,'--','core/src').decode().splitlines()
 for n in names:
  tag,path=n.split('\t');assert tag in ['A','M'];allfiles.setdefault(path,[]).append((sha,tag))
objects=[]
for path,changes in allfiles.items():
 for sha,_ in changes:objects.append(git('rev-parse',f'{sha}:{path}').strip())
 if any(tag=='M' for _,tag in changes):objects.append(git('rev-parse',f'{base}:{path}').strip())
# Fetch only the small set of source blobs, not art assets or complete dependency branches.
git('fetch','--no-tags','--stdin','origin',input=b'\n'.join(sorted(set(objects)))+b'\n')
for path,changes in allfiles.items():
 dst=out/path;dst.parent.mkdir(parents=True,exist_ok=True)
 for sha,tag in changes:
  src=git('show',f'{sha}:{path}')
  if tag=='A':assert not dst.exists(),path;dst.write_bytes(src);continue
  with tempfile.TemporaryDirectory() as td:
   before,other=P(td)/'before',P(td)/'src';before.write_bytes(git('show',f'{base}:{path}'));other.write_bytes(src)
   merged=git('merge-file','--union','-p',str(dst),str(before),str(other),allow=127);dst.write_bytes(merged)
print('Prepared core modules '+','.join(pins)+' under '+str(out))
from reconcile import reconcile;reconcile(out)
shutil.copy2(root/'lab/internet-2027/170-licensing/joint.rs',out/'core/examples/licensing170_joint.rs')
