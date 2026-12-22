"""Compute actual pair conflicts without overwriting a checkout or publishing integration commits."""
import argparse, itertools, json, subprocess
from pathlib import Path

def command(repo, *args, check=True):
    p=subprocess.run(["git","-C",str(repo),*args],capture_output=True,text=True)
    if check and p.returncode:
        raise RuntimeError(p.stderr or p.stdout)
    return p

def matrix(repo, manifest):
    pins=manifest["pins"]; base=manifest["base"]
    for sha in [base]+[pins[str(n)]["sha"] for n in range(132,139)]:
        command(repo,"cat-file","-e",sha+"^{commit}")
    result=[]
    for a,b in itertools.combinations(range(132,139),2):
        r=command(repo,"merge-tree","--write-tree","--no-messages","--name-only",
                  "--merge-base="+base,pins[str(a)]["sha"],pins[str(b)]["sha"],check=False)
        if r.returncode not in (0,1): raise RuntimeError(r.stderr)
        tree,*paths=r.stdout.strip().splitlines()
        if (not tree or (r.returncode == 1) != bool(paths)): raise ValueError("unrecognised merge-tree output")
        result.append(dict(pair=[a,b],tree=tree,conflicting_paths=paths))
    return dict(base=base, strategy="git merge-tree with explicit common base; not a runtime test",
                pairs=result,conflicted=sum(bool(x["conflicting_paths"]) for x in result))

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("repo",type=Path); args=ap.parse_args()
    m=json.loads(Path(__file__).with_name("manifest.json").read_text())
    print(json.dumps(matrix(args.repo,m),indent=2))
