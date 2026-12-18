"""Create a fresh *detached* sibling worktree for pinned native code. Never edit a source checkout.
Usage: python lab/internet-2027/183-language/joint-copy.py ../language-joint
The two dependency commits must already be fetched. Run from repository root."""
from pathlib import Path
import subprocess as sp
import sys
BASE='5f3e190d7498f94ad6a0635a7e2181822f46b224'
CAT='185d2e669735f689c3be99d30d9b14a8d69ce14c'
LOC='ea3f87bd1e0828243c4b2a29625eca8269e3a141'
dest=Path(sys.argv[1]).resolve()
if dest.exists() or dest.is_relative_to(Path.cwd()): raise SystemExit('Choose a new sibling directory')
def git(*args):return sp.check_output(['git',*args])
for sha in (BASE,CAT,LOC): assert git('cat-file','-t',sha).strip()==b'commit'
git('worktree','add','--detach',str(dest),'HEAD')
def apply(sha,*paths):
    diff=git('diff',BASE,sha,'--',*paths)
    if not diff:raise ValueError('Empty dependency diff')
    sp.run(['git','apply','--whitespace=nowarn'],cwd=dest,input=diff,check=True)
apply(LOC,'core/src','server/src','server/examples/localization114.rs','lab/internet-2027/114-localization/run.rs','viewer/app')
apply(CAT,'core/src/catalog','core/src/lib.rs','core/src/store.rs','server/src/catalog.rs')
# Keep both routes; the two experimental branches insert alongside /api/world.
wire=git('diff',BASE,CAT,'--','server/src/lib.rs').decode().splitlines()
adds=[l[1:] for l in wire if l.startswith('+') and not l.startswith('+++')]
assert adds==['mod catalog;', '        .route("/api/internet/catalog", get(catalog::read))']
p=dest/'server/src/lib.rs'
s=p.read_text()
for anchor,extra in zip(['pub mod adapter;','        .route("/api/world", get(api_world))'],adds):
    assert s.count(anchor)==1 and extra not in s
    s=s.replace(anchor,anchor+'\n'+extra)
p.write_text(s)
ex=dest/'core/examples/lang183.rs'
assert not ex.exists()
ex.parent.mkdir(parents=True,exist_ok=True)
ex.write_bytes((dest/'lab/internet-2027/183-language/joint97.rs').read_bytes())
sp.run(['git','diff','--check'],cwd=dest,check=True)
