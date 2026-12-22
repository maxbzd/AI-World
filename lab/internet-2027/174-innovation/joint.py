"""Stage pinned production changes on a NEW disposable detached checkout only.

Usage: git worktree add --detach /tmp/joint174 <reviewed SHA>; cd /tmp/joint174;
git fetch --filter=blob:none origin <three pins>; python3 lab/internet-2027/174-innovation/joint.py
No commit, push, or replacement of an entire branch. Refuses nontrivial overlap.
"""
from pathlib import Path
import subprocess as s
BASE="5f3e190d7498f94ad6a0635a7e2181822f46b224"
P69="75e1adf1676ef7bd44ac780916e0a42f81cb915f"
P148="cd23bcaf005d18948f0334483646df6242bb8901"
P172="3b997c19bb8c4d9bf0f9b72b0461c194bb87c2ad"
def git(*args,input=None):
    return s.run(["git",*args],input=input,stdout=s.PIPE,check=True).stdout
if s.run(["git","symbolic-ref","-q","HEAD"],stdout=s.DEVNULL).returncode==0 or git("status","--porcelain").strip():
    raise SystemExit("Needs a CLEAN detached temporary checkout")
for p in ["core/src/discovery.rs","core/tests/discovery.rs"]:
    assert git("rev-parse",f"{P69}:{p}")==git("rev-parse",f"HEAD:{p}"),p
for dep,lab in [(P148,"lab/internet-2027/148-composer"),(P172,"lab/internet-2027/172-choice")]:
    # 3-way can leave genuine conflicts: do not guess which engine to replace.
    patch=git("diff","--binary",BASE,dep,"--","core","server",lab)
    merged=s.run(["git","apply","--3way","--index","-"],input=patch,stderr=s.PIPE)
    if merged.returncode:
        pending=git("diff","--name-only","--diff-filter=U").decode().splitlines()
        for name in pending:
            f=Path(name); rows=f.read_text().splitlines(True); out=[]
            while rows:
                ln=rows.pop(0)
                if not ln.startswith("<<<<<<< "):out.append(ln);continue
                a=[];b=[]
                while not rows[0].startswith("======="):a.append(rows.pop(0))
                rows.pop(0)
                while not rows[0].startswith(">>>>>>> "):b.append(rows.pop(0))
                rows.pop(0)
                # Only adjacent independent module registrations; no policy code.
                if name!="core/src/lib.rs" or not all(q.strip().startswith("pub mod ") for q in a+b):
                    raise SystemExit(f"Unresolved overlap: {name}")
                out.extend(dict.fromkeys(a+b))
            f.write_text("".join(out));git("add",name)
        if not pending:raise SystemExit(merged.stderr.decode())
# The core integration test includes the real public-feed module. The pinned
# composer branch adds a server-only tempfile test there; expose its exact
# workspace dev dependency to this disposable combined test target only.
test_dep=next(line for line in Path("server/Cargo.toml").read_text().splitlines() if line.startswith("tempfile ="))
manifest=Path("core/Cargo.toml"); text=manifest.read_text()
if "[dev-dependencies]" not in text:
    manifest.write_text(text+"\n[dev-dependencies]\n"+test_dep+"\n")
else:
    raise SystemExit("review changed dev dependencies before staging")
# Cargo.lock already pins tempfile (used by the server). Add just its edge
# to the temporary core package; do not resolve/download Windows-only crates.
lock=Path("Cargo.lock")
blocks=lock.read_text().split("[[package]]")
core=next(i for i,b in enumerate(blocks) if b.startswith('\nname = "aiworld-core"\n'))
mark=' "serde_json",\n'
assert blocks[core].count(mark)==1 and ' "tempfile",' not in blocks[core]
blocks[core]=blocks[core].replace(mark,mark+' "tempfile",\n')
lock.write_text("[[package]]".join(blocks))
print("staged pin 69 identical production module + 148",P148,"+ 172",P172)
