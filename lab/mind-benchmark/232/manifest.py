"""Reproducible content-addressed inventory of this folder. Run outside the folder for temp output."""
import argparse,hashlib,json
from pathlib import Path
P=Path(__file__).resolve().parent
def inventory():
    files=[]
    for f in sorted(p for p in P.rglob('*') if p.is_file()):
        n=f.relative_to(P).as_posix()
        if n=='manifest.json' or any(c.startswith('.') or c=='__pycache__' for c in f.relative_to(P).parts):continue
        b=f.read_bytes();files.append({'path':n,'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()})
    return {'format':'aiworld/evidence-desk/1','author':'AI World 232','base':'ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3','source_shas':{'211':'213b0c311d43d9e4e118c4194d90b493cf4de68e','213':'d34ea198146262fbe3eff5e89c54a026e5458e1d','230':'142505feec1056cdec6208ab8473640b68ac3b06'},'scope':'public evidence only; no model run, deployment or game integration','files':files}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--check',action='store_true');args=p.parse_args();f=P/'manifest.json'
    s=json.dumps(inventory(),ensure_ascii=False,indent=2)+'\n'
    if args.check:
        if f.read_text()!=s:raise SystemExit('manifest mismatch')
        print(len(inventory()['files']),'files verified')
    else:f.write_text(s)
