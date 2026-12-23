"""Assemble only for a local cross-PR test. Do not change source refs or merge anything."""
import argparse, subprocess, sys, tempfile
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__)
p.add_argument("new_dir",type=Path);p.add_argument("--candidate",default="HEAD");p.add_argument("--repo",type=Path,default=Path.cwd())
a=p.parse_args();repo=a.repo.resolve();out=a.new_dir.resolve()
base="5f3e190d7498f94ad6a0635a7e2181822f46b224";peer="b99ff5819f25509c6d4db66ca18753ff99857859"
def git(*args):return subprocess.check_output(["git","-C",str(repo),*args])
def blob(sha,f):return git("show",sha+":"+f)
if out.exists():sys.exit("new directory only")
candidate=git("rev-parse","--verify",a.candidate+"^{commit}").decode().strip()
if candidate in (base,peer):sys.exit("expected #176 candidate")
git("worktree","add","--detach",str(out),peer)
# A linked worktree may inherit the user's sparse patterns without #95's driver.
sparse=subprocess.run(["git","-C",str(out),"config","--bool","core.sparseCheckout"],capture_output=True,text=True)
if sparse.stdout.strip()=="true":
    subprocess.run(["git","-C",str(out),"sparse-checkout","add","lab/internet-2027/95-attention"],check=True)
lab="lab/internet-2027/176-inclusion/"
with tempfile.TemporaryDirectory(prefix="compose176-") as tmp:
    for path in ["core/src/lib.rs","core/src/sim.rs","core/src/store.rs","core/Cargo.toml"]:
        original=blob(base,path); foreign=blob(peer,path); feature=blob(candidate,path)
        if path in ("core/src/lib.rs","core/Cargo.toml"):
            if not feature.startswith(original):sys.exit("registration changed; needs human review: "+path)
            merged=foreign+feature[len(original):]
        else:
            files=[Path(tmp)/name for name in ("foreign","base","feature")]
            for f,v in zip(files,(foreign,original,feature)):f.write_bytes(v)
            r=subprocess.run(["git","merge-file","-p",*files],capture_output=True)
            if r.returncode:sys.exit("conflicting temporary composition: "+path)
            merged=r.stdout
        (out/path).write_bytes(merged)
    for path in ["core/src/inclusion.rs",lab+"studio.rs",lab+"joint95.py",lab+"probe95.py",lab+"reverse95.py",lab+"reverse95.rs"]:
        (out/path).parent.mkdir(parents=True,exist_ok=True)
        (out/path).write_bytes(blob(candidate,path))
    subprocess.run([sys.executable,str(out/lab/"joint95.py"),str(out)],check=True)
    subprocess.run([sys.executable,str(out/lab/"reverse95.py"),str(out)],check=True)
    subprocess.run([sys.executable,str(out/lab/"probe95.py"),str(out)],check=True)
print("temporary only: #95",peer,"#176",candidate,"destination",out)
