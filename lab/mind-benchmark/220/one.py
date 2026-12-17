"""Record your own public fixture: trusted experiment setup and proposal are separate files."""
import argparse,json,tempfile
from pathlib import Path
from trace import strict,canonical,record
def read(file):
    with Path(file).open("rb") as f:data=f.read(65537)
    if len(data)>65536:raise ValueError("input too large")
    return strict(data.decode("utf8"))
if __name__=="__main__":
    ap=argparse.ArgumentParser()
    for key in ("probe","pack","context","proposal"):ap.add_argument(key)
    ap.add_argument("--seed",type=int,default=22367);a=ap.parse_args()
    try:
        ctx,p=read(a.context),read(a.proposal)
        with tempfile.TemporaryDirectory() as d:
            row=record(a.probe,a.pack,Path(d),dict(id="single",context=ctx,proposal=p,goal_origin="external synthetic fixture"),a.seed)
        print(canonical(row))
        if row["status"]=="stopped":raise SystemExit(2)
    except ValueError as ex:ap.exit(2,str(ex)+"\n")
