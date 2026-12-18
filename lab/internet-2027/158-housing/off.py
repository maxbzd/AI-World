"""Open the same untouched seven-day stock profile in two binaries."""
import argparse
import json
import sqlite3
import tempfile
from pathlib import Path
from time import perf_counter
from measure import history, run

def on_copy(src,path,exe):
    with sqlite3.connect(src) as a, sqlite3.connect(path) as b:
        a.backup(b)
    started=perf_counter()
    _,peak=run([exe,"run","--db",path,"--days","60","--mind","mock"])
    ms=(perf_counter()-started)*1000
    return history(path),dict(ms=round(ms,2),peak_kib=peak)

def check(root,seed,args):
    src=root/"old.db"
    run([args.stock,"new","--db",src,"--seed",str(seed),"--residents","16"])
    run([args.stock,"run","--db",src,"--days","7","--mind","mock"])
    before=history(src)
    old,new=(args.stock,args.bin/"aiworld")
    if seed%2==0:
        a,at=on_copy(src,root/"a.db",old)
        b,bt=on_copy(src,root/"b.db",new)
    else:
        b,bt=on_copy(src,root/"b.db",new)
        a,at=on_copy(src,root/"a.db",old)
    assert history(src)==before
    assert a==b,(seed,a,b)
    print(json.dumps(dict(seed=seed,rows=a["rows"],sha256=a["sha256"],bytes=a["bytes"],
        now=a["now"],meets=a["meets"],stock=at,off=bt)),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--stock",type=Path,required=True)
    p.add_argument("--bin",type=Path,required=True)
    p.add_argument("seeds",type=int,nargs="+")
    args=p.parse_args()
    for seed in args.seeds:
        with tempfile.TemporaryDirectory(prefix="housing-off-") as name:
            check(Path(name),seed,args)
