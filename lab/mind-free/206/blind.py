"""Offline blinding utility for a future authorized matched run. Never call a model here."""
import argparse, hashlib, json, os, secrets
from pathlib import Path
from collections import Counter

def enc(x):return (json.dumps(x,ensure_ascii=False,sort_keys=True)+'\n').encode()
def pack(cases, rows, rng):
    index={};order=[];key={}
    for family in cases['pairs']:
        for j,name in enumerate(['input','alternative']):
            cid=f"{family['family']}-{j}"
            index[cid]=(family[name],family['checks'][j])
    seen=set()
    for row in rows:
        cid,method=row['case_id'],row['method']
        if cid not in index or method not in ('rules','base','adapter') or (cid,method) in seen:raise ValueError('unknown or repeated attempt')
        seen.add((cid,method))
        success=row['status']=='ok';a=row.get('output')
        if success:
            if type(a)!=dict or set(a)!={'intent','first_step','rationale','abstain'} or type(a['abstain'])!=bool or not all(type(a[k])==str and a[k].strip() for k in ('intent','first_step','rationale')):raise ValueError('unscorable successful answer')
        elif a is not None:raise ValueError('failed attempt with text')
        token=secrets.token_hex(12)
        key[token]={'case_id':cid,'method':method,'status':row['status'],'latency_ms':row['latency_ms'],'revision':row['model_revision'],'seed':row['seed']}
        order.append({'label':token,'situation':index[cid][0],'criteria':index[cid][1],'output':a,'missing_or_failed':not success})
    if len(seen)!=len(index)*3:raise ValueError('need one explicit result (including non-run) per arm and case')
    rng.shuffle(order)
    return order,key

def main():
    p=argparse.ArgumentParser();p.add_argument('results',type=Path);p.add_argument('anonymous',type=Path);p.add_argument('private_key',type=Path)
    a=p.parse_args()
    if a.private_key.parent.resolve()==a.anonymous.parent.resolve():p.error('store the private key in a separate private directory')
    cases=json.loads(Path(__file__).with_name('prereg.json').read_bytes())
    rows=[json.loads(x) for x in a.results.read_bytes().splitlines()]
    view,key=pack(cases,rows,secrets.SystemRandom())
    raw=enc(view)
    flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL
    with os.fdopen(os.open(a.private_key,flags,0o600),'wb') as f:f.write(enc({'ratings_sheet_sha256':hashlib.sha256(raw).hexdigest(),'mapping':key}))
    with a.anonymous.open('xb') as f:f.write(raw)
if __name__=='__main__':main()
