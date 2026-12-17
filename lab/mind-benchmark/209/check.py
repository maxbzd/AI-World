"""Validate published evidence without internet or weight downloads."""
import argparse, hashlib, json,sys
from pathlib import Path
from audit import audit,load211
from engine import canonical
D=Path(__file__).resolve().parent
def check(inputs,negative=False):
    manifest=json.loads((D/'manifest.json').read_text());m=load211(inputs);m.check(m.schema('manifest'),manifest)
    for f in manifest['files']:
        b=(D/f['path']).read_bytes()
        if len(b)!=f['bytes'] or hashlib.sha256(b).hexdigest()!=f['sha256']:raise ValueError('changed '+f['path'])
    m,d,j=audit(inputs,D/'evidence')
    if negative:
        d['attempts'][0].update(status='ok',raw_output=None,output=None)
        m.join(d)
        raise AssertionError('negative control unexpectedly accepted')
    return j
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('inputs',type=Path);ap.add_argument('--negative',action='store_true');a=ap.parse_args()
    try:print(canonical(check(a.inputs,a.negative)))
    except ValueError as e:print(e,file=sys.stderr);sys.exit(2)
