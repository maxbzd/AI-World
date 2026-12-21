"""Probe real merge trees for *exact* inputs; no checkout or branch is updated."""
import argparse, itertools, json, os, subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
def run(*cmd, codes=(0,)):
    env = dict(os.environ, GIT_AUTHOR_NAME="April lab", GIT_AUTHOR_EMAIL="lab@example.invalid",
               GIT_AUTHOR_DATE="2001-01-01T00:00:00+00:00", GIT_COMMITTER_DATE="2001-01-01T00:00:00+00:00",
               GIT_COMMITTER_NAME="April lab", GIT_COMMITTER_EMAIL="lab@example.invalid")
    r = subprocess.run(["git", *cmd], capture_output=True, text=True, env=env, timeout=240)
    if r.returncode not in codes:
        raise RuntimeError((cmd, r.returncode, r.stderr[-1200:]))
    return r
def merge(base,left,right):
    r = run("merge-tree","--write-tree","--name-only","--messages","--merge-base="+base,left,right,codes=(0,1))
    parts = r.stdout.split("\n\n",1)[0].splitlines()
    if not parts or len(parts[0])!=40 or (r.returncode and len(parts)<2):
        raise ValueError("unexpected merge-tree output")
    return {"tree":parts[0],"conflicts":parts[1:],"clean":not r.returncode}
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("--out",type=Path,required=True);a=ap.parse_args()
    plan=json.loads((HERE/"manifest.json").read_text());base=plan["baseline"];pins=plan["pins"]
    for sha in [base]+[p["sha"] for p in pins]:
        if run("rev-parse",sha+"^{commit}").stdout.strip()!=sha:raise ValueError("pin mismatch")
    cumulative=[];previous=base
    for p in pins:
        m=merge(base,previous,p["sha"]);cumulative.append({"through":p["task"],**m})
        if not m["clean"]:break
        previous=run("commit-tree",m["tree"],"-p",previous,"-m","temporary exact-pin composition").stdout.strip()
    pairs=[]
    for x,y in itertools.combinations(pins,2):
        m=merge(base,x["sha"],y["sha"])
        pairs.append({"pair":[x["task"],y["task"]],**m})
    result={"baseline":base,"cumulative":cumulative,"pairs":pairs,
            "full_tree_clean":len(cumulative)==len(pins) and cumulative[-1]["clean"],
            "build_verified":False,"note":"Clean text merge is not acceptance. Conflicted temporary trees are never executed."}
    a.out.write_text(json.dumps(result,indent=2)+"\n")
    print(f"{len(pairs)} real pairwise merges; {sum(not m['clean'] for m in pairs)} conflicted; cumulative stopped at {cumulative[-1]['through']}.")
if __name__=="__main__":main()

