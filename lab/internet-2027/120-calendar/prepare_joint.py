"""Build an isolated native core tree from exact Git objects. Never modifies any ref.
Usage: python3 lab/internet-2027/120-calendar/prepare_joint.py CHECKED_CALENDAR_SHA EMPTY_DIR"""
import json,re,subprocess,sys,tempfile
from pathlib import Path
BASE='5f3e190d7498f94ad6a0635a7e2181822f46b224';ATT='b99ff5819f25509c6d4db66ca18753ff99857859';MAIL='5cfaa9dc67000ed5b7734813d641e1c922b50a58'
sha,dst=sys.argv[1],Path(sys.argv[2]).resolve();root=Path(__file__).resolve().parents[3];here=Path(__file__).resolve().parent
if not re.fullmatch('[0-9a-f]{40}',sha) or dst.exists():raise ValueError('Require exact SHA and new empty destination')
def git(*cmd,check=True):return subprocess.run(['git','-C',root,*cmd],stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=check)
for x in [sha,BASE,ATT,MAIL]:git('cat-file','-e',x+'^{commit}')
dst.mkdir(parents=True)
paths=['Cargo.toml','Cargo.lock','core','app/Cargo.toml','app/src','server/Cargo.toml','server/src','data/world/kyiv-2019','data/initiative-needs','data/initiative-needs-atlas','data/world/cities','data/world/migration.toml','data/world/start_cities.toml','data/taxonomy','lab/fixtures.json','lab/study-v1.json','lab/initiatives/weights.json','lab/idea_diversity','lab/fork_lab']
for f in git('ls-tree','-r','--name-only',sha,'--',*paths).stdout.decode().splitlines():
 p=dst/f;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(git('show',sha+':'+f).stdout)
for pin in (ATT,MAIL):
 for f in git('diff','--name-only',BASE,pin,'--','core/src','core/Cargo.toml').stdout.decode().splitlines():
  p=dst/f;p.parent.mkdir(parents=True,exist_ok=True);b=git('show',BASE+':'+f,check=False);new=git('show',pin+':'+f).stdout
  if not b.returncode and p.read_bytes()!=b.stdout:
   with tempfile.TemporaryDirectory() as d:
    a=Path(d)/'base';a.write_bytes(b.stdout);z=Path(d)/'peer';z.write_bytes(new)
    m=subprocess.run(['git','merge-file','--diff3','-p',p,a,z],capture_output=True)
    if m.returncode not in (0,1,2,3):raise ValueError(f)
    merged=m.stdout.decode()
    def inserts(match):
     if match[2].strip():raise ValueError('unresolved semantic conflict '+f)
     return match[1]+match[3]
    merged=re.sub(r'^<<<<<<< [^\n]*\n(.*?)^\|\|\|\|\|\|\| [^\n]*\n(.*?)^=======\n(.*?)^>>>>>>> [^\n]*\n',inserts,merged,flags=re.M|re.S);assert '<<<<<<<' not in merged
    new=merged.encode()
  p.write_bytes(new)
# Feed the *actual* provider's live slot (including cancellation, permissions and expiry)
# into temporal matching. No synthetic shared reservation and no second budget debit.
file=dst/'core/src/calendar120/mod.rs';s=file.read_text();anchor='&& !work(person, v)';assert s.count(anchor)==1
s=s.replace(anchor,anchor+'''
                                    && w.attention.last_slot(id,SimTime(v)).is_some_and(|slot|
                                        slot.state == crate::attention::State::Active
                                        && slot.start_minute<=v && slot.app_id == if m.service==Service::Zoom {12001} else {12002}
                                        && matches!(slot.activity,crate::attention::Use::Video|crate::attention::Use::Call))''')
file.write_text(s);ex=dst/'core/examples/calendar120_joint.rs';ex.parent.mkdir(exist_ok=True);ex.write_bytes((here/'joint.rs').read_bytes())
(dst/'pins.json').write_text(json.dumps({'calendar':sha,'attention':ATT,'mail':MAIL},indent=2)+'\n');print(dst)
