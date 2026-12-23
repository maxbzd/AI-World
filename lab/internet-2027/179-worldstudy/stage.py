"""Create a disposable source overlay for the exact November inputs, never update a Git ref."""
from pathlib import Path
import argparse, hashlib, json, subprocess, tempfile
from collections import defaultdict
def g(*args):return subprocess.check_output(["git",*map(str,args)])
def blob(rev,path):
    line=g("ls-tree","-z",rev,"--",path)
    if not line:return None
    tag=line.split(b"\t")[0].split()
    if tag[0] not in (b"100644",b"100755") or tag[1]!=b"blob":raise ValueError("unsupported non-file input "+path)
    return g("cat-file","blob",tag[2].decode())
def main(dest):
    m=json.loads(Path(__file__).with_name("manifest.json").read_text()); base=m["base"]; deps=m["november_heads"]
    dest.mkdir(parents=False,exist_ok=False); changes=defaultdict(list);counts={}
    for n,data in sorted(deps.items(),key=lambda t:int(t[0])):
        s=data["sha"]
        assert g("rev-parse",s+"^{commit}").decode().strip()==s
        paths=[v.decode() for v in g("diff","--no-renames","--name-only","-z",base,s,"--","core","server","app","data","Cargo.toml","Cargo.lock").split(b"\0") if v]
        counts[n]=len(paths)
        for path in paths:changes[path].append((n,s))
    conflicts=[]; hashes={}; overlaps={}
    for path,edges in sorted(changes.items()):
        anc=blob(base,path); cur=anc
        if len(edges)>1:overlaps[path]=[n for n,_ in edges]
        for n,s in edges:
            inc=blob(s,path)
            if cur==anc or cur==inc:cur=inc;continue
            if any(v is None for v in (anc,cur,inc)):
                conflicts.append(dict(path=path,adding=n,kind="add/delete"));break
            with tempfile.TemporaryDirectory() as td:
                x,y,z=[Path(td)/i for i in ("ours","base","theirs")]
                for f,v in zip((x,y,z),(cur,anc,inc)):f.write_bytes(v)
                r=subprocess.run(["git","merge-file","-p","--diff3","-L","accumulated","-L","base","-L",n,str(x),str(y),str(z)],capture_output=True)
                if r.returncode==0:cur=r.stdout;continue
                if not 1<=r.returncode<=127:raise RuntimeError(r.stderr)
                conflicts.append(dict(path=path,adding=n,hunks=r.returncode))
                f=dest/(path+".conflict");f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(r.stdout)
                break
        else:
            if cur is not None:
                f=dest/path;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(cur);hashes[path]=hashlib.sha256(cur).hexdigest()
    return dict(base=base,source_sha={n:d["sha"] for n,d in deps.items()},changed_game_files=counts,
                overlaps=overlaps,conflicts=conflicts,clean_overlay_files=hashes,
                verdict="source_conflicts" if conflicts else "source_only_not_yet_built",integrated_run=False)
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("new_dir",type=Path);args=p.parse_args()
    print(json.dumps(main(args.new_dir),indent=2))
