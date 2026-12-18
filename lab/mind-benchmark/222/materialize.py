"""Offline extraction from git object databases; no fetch, merging or shared worktree."""
import argparse,subprocess
from pathlib import Path
from inputs import FILES,PINS,read
def main():
    p=argparse.ArgumentParser()
    p.add_argument("git_repo",type=Path);p.add_argument("fresh_out",type=Path)
    a=p.parse_args();a.fresh_out.mkdir(exist_ok=False)
    for f in FILES:
        n=int(f.split("/")[0])
        b=subprocess.check_output(["git","-C",str(a.git_repo),"show",PINS[n]+":lab/mind-benchmark/"+f])
        path=a.fresh_out/f;path.parent.mkdir(exist_ok=True)
        with path.open("xb") as dest:dest.write(b)
        read(a.fresh_out,f)
if __name__=="__main__":main()
