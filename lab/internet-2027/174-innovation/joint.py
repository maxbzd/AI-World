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
print("staged pin 69 identical production module + 148",P148,"+ 172",P172)
