"""Portable alternative to the byte-identical prebuilt gate.
Export two exact local Git trees and compile locked/offline into separate new
targets; never bless caller-supplied binaries. Requires pre-cached dependencies.
"""
import argparse, json, os, shutil, subprocess, tempfile
from pathlib import Path
from types import SimpleNamespace
from native164 import RUNTIME, digest, need, run
BASE="5f3e190d7498f94ad6a0635a7e2181822f46b224"

def export_project(repo, ref, dest):
    sha=subprocess.check_output(["git","-C",repo,"rev-parse",ref+"^{commit}"],text=True).strip()
    need(sha==ref,"checkout version mismatch")
    src=dest/"source"; src.mkdir(parents=True)
    # Only the pinned project trees; not a user's worktree, DB or dotfiles.
    names=[".cargo","Cargo.toml","Cargo.lock","core","server","app/Cargo.toml","app/src",
           "data/world/kyiv-2019","data/initiative-needs","data/initiative-needs-atlas",
           "viewer/index.html","viewer/app.js","viewer/app","providers.toml",
           "lab/idea_diversity", "lab/study-v1.json", "lab/fixtures.json",
           "lab/initiatives/weights.json", "lab/world-v6/80-social/run.rs"]
    with tempfile.TemporaryFile(dir=dest) as archive:
        subprocess.run(["git","-C",repo,"archive",sha,"--",*names],stdout=archive,check=True)
        archive.seek(0)
        subprocess.run(["tar","-xf","-","-C",str(src)],stdin=archive,check=True)
    return src

def build(repo, ref, package, name, dest):
    src=export_project(repo,ref,dest)
    env=os.environ|{"CARGO_TARGET_DIR":str(dest/"target"),"CARGO_INCREMENTAL":"0",
                    "CARGO_BUILD_JOBS":"1","CARGO_PROFILE_DEV_DEBUG":"0"}
    subprocess.run(["cargo","build","--locked","--offline","-p",package,"--bin",name],cwd=src,env=env,check=True)
    return dest/"target"/"debug"/name,src

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo",required=True); p.add_argument("--work-parent",required=True)
    p.add_argument("--seeds",type=int,nargs="+",required=True); a=p.parse_args()
    repo=Path(a.repo).resolve()
    need(shutil.disk_usage(a.work_parent).free>=2*1024**3,"need at least 2 GiB for two clean builds")
    with tempfile.TemporaryDirectory(dir=a.work_parent,prefix="world171-build-") as d:
        root=Path(d)
        stock,_=build(repo,BASE,"aiworld-core","aiworld",root/"base")
        server,src=build(repo,RUNTIME,"aiworld-server","aiworld-server",root/"candidate")
        context=SimpleNamespace(stock=str(stock),server=str(server),viewer=str(src/"viewer"),pack=str(src/"data/world/kyiv-2019"))
        identities={"build":"fresh locked/offline","runtime_sha":RUNTIME,
                    "stock_sha256":digest(stock),"server_sha256":digest(server)}
        for seed in a.seeds:
            print(json.dumps(run(context,seed)|identities,sort_keys=True),flush=True)
