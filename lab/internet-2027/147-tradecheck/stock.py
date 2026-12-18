"""Generate paired stock A/A saves for the pinned real R6 CLI with its local MockMind."""
import argparse, os, subprocess
from pathlib import Path
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("binary",type=Path);p.add_argument("pack",type=Path);p.add_argument("output",type=Path)
    p.add_argument("seeds",nargs="+",type=int);a=p.parse_args()
    a.output.mkdir(exist_ok=False,parents=True)
    for seed in a.seeds:
        for arm in ("A","AA"):
            db=a.output/f"{seed}-{arm}.db"
            for args in (["new","--seed",str(seed),"--residents","8"],["run","--days","180","--mind","mock"]):
                subprocess.run([str(a.binary.resolve()),*args,"--db",str(db),"--pack",str(a.pack.resolve())],
                    env={**os.environ,"AIWORLD_SOCIAL":"OFF"},check=True)
if __name__=="__main__": main()
