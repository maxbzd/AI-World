"""Stage all pinned gameplay diffs in a NEW private tree; never switch/merge repository refs."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import subprocess as sp
import tempfile

def git(*args):
    return sp.check_output(["git",*args])

def version(rev,path):
    ls=git("ls-tree",rev,"--",path).decode().split()
    return git("cat-file","blob",ls[2]) if ls else None

def stage(dst):
    dst=Path(dst).resolve()
    dst.mkdir(parents=False,exist_ok=False)
    manifest=json.loads(Path(__file__).with_name("manifest.json").read_text())
    base=manifest["base"]
    changes=defaultdict(list); by_task={}
    for n,data in manifest["cohort"].items():
        ref=data["sha"]
        if git("rev-parse",ref+"^{commit}").decode().strip()!=ref:
            raise ValueError("missing pinned commit "+n)
        paths=git("diff","--no-renames","--name-only",base,ref,"--","core","server","app").decode().splitlines()
        by_task[n]=len(paths)
        for path in paths:changes[path].append((n,ref))
    report={"base":base,"module_files":by_task,"unique_changed":len(changes),"overlap":{},
            "conflicts":[],"assembled_paths":0,"digest":{}}
    for path,parts in sorted(changes.items()):
        p=dst/path; p.parent.mkdir(parents=True,exist_ok=True)
        ancestor=version(base,path);merged=ancestor
        if len(parts)>1:report["overlap"][path]=[n for n,_ in parts]
        for n,ref in parts:
            incoming=version(ref,path)
            if merged==ancestor or merged==incoming:merged=incoming;continue
            if ancestor is None or incoming is None or merged is None:
                report["conflicts"].append({"file":path,"adding":n,"reason":"create/delete collision"})
                break
            with tempfile.TemporaryDirectory() as td:
                a,b,c=[Path(td)/x for x in ("prior","base","incoming")]
                for dest,buf in [(a,merged),(b,ancestor),(c,incoming)]:dest.write_bytes(buf)
                proc=sp.run(["git","merge-file","--diff3","-p","-L","previous","-L","base","-L",n,
                          str(a),str(b),str(c)],capture_output=True)
                if proc.returncode==0:merged=proc.stdout;continue
                if proc.returncode<0 or proc.returncode>127:raise RuntimeError(proc.stderr)
                report["conflicts"].append({"file":path,"adding":n,"hunks":proc.returncode})
                p.with_name(p.name+".conflict").write_bytes(proc.stdout)
                break
        else:
            if merged is not None:
                p.write_bytes(merged);report["digest"][path]=sha256(merged).hexdigest()
            report["assembled_paths"]+=1
    report["status"]="source-conflicts" if report["conflicts"] else "source-only-not-built"
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("new_tree",type=Path)
    a=p.parse_args();print(json.dumps(stage(a.new_tree),indent=2))
