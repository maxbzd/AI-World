"""Build a deterministic transport archive from a trusted pinned checkout and the two allowed inputs."""
import argparse, json, zipfile
from pathlib import Path
from packet import HERE,PINS,payload,partitions,hashed,need
ENGINE=['README.md','packet.py','train.py','snapshot.json','test246.py','handoff.json','manifest.json']
def build(folder,out):
    partitions({s:payload(s,folder) for s in PINS})
    files={n:HERE/n for n in ENGINE}
    lock=json.loads((HERE/'manifest.json').read_bytes())['package_sha256']
    for name,src in files.items():
        if name!='manifest.json':need(hashed(src)==lock[name],'package member: '+name)
    files.update({'data/'+s+'.jsonl':folder/(s+'.jsonl') for s in PINS})
    with zipfile.ZipFile(out,'x',compression=zipfile.ZIP_STORED) as z:
        for name,p in sorted(files.items()):
            i=zipfile.ZipInfo(name,date_time=(2026,1,1,0,0,0));i.external_attr=0o100600<<16;z.writestr(i,p.read_bytes())
    return hashed(out)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('data',type=Path);p.add_argument('new_zip',type=Path);a=p.parse_args();print(build(a.data,a.new_zip))
