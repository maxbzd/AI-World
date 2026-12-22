"""Create a private *CLI-only* four-module test tree, never a release or a merge.
Requires exact Git objects in manifest; destination must not exist. Does not edit the repository.
"""
import argparse
import collections
import difflib
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tarfile

HERE=Path(__file__).resolve().parent
PARTS=(132,133,134,136)

def git(repo,*args):
    return subprocess.check_output(["git","-C",str(repo),*args])

def combine(path,base,versions):
    if len(versions)==1:
        return next(iter(versions.values()))
    if path=="core/Cargo.toml":
        # Both heads add the same default-run in different places.
        return versions[133]
    b=base.decode().splitlines(keepends=True)
    edits=collections.defaultdict(list)
    for owner,new in versions.items():
        lines=new.decode().splitlines(keepends=True)
        for tag,i,j,k,l in difflib.SequenceMatcher(a=b,b=lines,autojunk=False).get_opcodes():
            if tag!="equal":
                val=lines[k:l]
                if val not in [v for _,v in edits[i,j]]:
                    edits[i,j].append((owner,val))
    end=len(b)
    for (i,j),items in sorted(edits.items(),reverse=True):
        if j>end: raise ValueError(f"overlap in {path} at {i}:{j}")
        end=i
        if len(items)>1 and i!=j:
            if path!="core/src/store.rs" or len(items)!=2 or {o for o,_ in items}!={133,134} or not any("visit(row.get(2)?" in v for v in b[i:j]):
                raise ValueError(f"unreviewed replacement in {path} {i}:{j}")
            # Both changes validate the stored event index; enforce exact kind and subject
            # for ALL variants instead of silently dropping one module's validation.
            value=['            let ev: Event = serde_json::from_str(payload).context("corrupt event payload")?;\n',
                   '            if ev.kind() != row.get_ref(3)?.as_str()? || ev.subject() != row.get(4)? { bail!("joint: corrupt journal index"); }\n',
                   '            visit(row.get(2)?, t, ev)?;\n']
        else:
            value=[line for _,part in items for line in part]
        b[i:j]=value
    return "".join(b).encode()

def build_tree(repo,out):
    manifest=json.loads((HERE/"manifest.json").read_text())
    base=manifest["base"]; pins={k:manifest["pins"][str(k)]["sha"] for k in PARTS}
    if out.exists(): raise ValueError("destination exists; use a fresh directory")
    out.mkdir(parents=True)
    # Export only tracked objects; never slurp untracked files or symlink back into a
    # live checkout. A --locked build cannot modify another workspace's lockfile.
    def export(sha, paths):
        p=subprocess.Popen(["git","-C",str(repo),"archive",sha,*paths],stdout=subprocess.PIPE)
        with p, tarfile.open(fileobj=p.stdout,mode="r|") as archive:
            archive.extractall(out,filter="data")
        if p.returncode: raise ValueError("could not export "+sha)
    export(base,["Cargo.toml","Cargo.lock",".cargo","app/Cargo.toml","app/src/main.rs",
                 "server/Cargo.toml","server/src/lib.rs","server/src/main.rs","core","data","providers.toml",
                 "lab/initiatives","lab/idea_diversity","lab/study-v1.json","lab/fixtures.json"])
    # Test/example includes, not footage, databases or someone else's results.
    export(pins[134],["lab/internet-2027/134-learn/run.rs"])
    export(pins[136],["lab/internet-2027/136-creative/common.rs"])
    edits=collections.defaultdict(dict)
    for owner,sha in pins.items():
        for p in git(repo,"diff","--name-only",base,sha,"--","core").decode().splitlines():
            edits[p][owner]=git(repo,"show",f"{sha}:{p}")
    writes={}
    for p,versions in edits.items():
        target=out/p
        raw=combine(p,target.read_bytes() if target.is_file() else b"",versions)
        target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
        writes[p]=hashlib.sha256(raw).hexdigest()
    shutil.copyfile(HERE/"creative139.rs",out/"core/examples/creative139.rs")
    return dict(scope="four-module CLI sandbox; not Desktop/server or half-year",base=base,pins=pins,
                files=writes)

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("repo",type=Path);ap.add_argument("out",type=Path)
    a=ap.parse_args();print(json.dumps(build_tree(a.repo.resolve(),a.out.resolve()),indent=2))
