"""Pinned, offline, Linux CPU-only preflight for the optional pretrained run."""
import argparse, hashlib, importlib.metadata as md, json, os, re, shutil, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REV = "cdbee75f17c01a7cc42f958dc650907174af0554"
PINS = {"train":"956ad7930e8df6dd3a8def624b548417ae070234787abea2ccd4df6fd59c0d5b",
        "validation":"1e2aad3fd83668466b8cb76aa4fd37a6b30047ab3f273dedbb8d0aa64105cc84"}
RUNTIME = {"torch":"2.6.0", "transformers":"4.57.3", "tokenizers":"0.22.2",
           "safetensors":"0.6.2", "jinja2":"3.1.6"}
GIB=1024**3
def need(v,s):
    if not v: raise ValueError(s)
def canon(v): return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def sha(b): return hashlib.sha256(b).hexdigest()
def hashed(path,kind="sha256"):
    digest=hashlib.new(kind)
    with path.open('rb') as f:
        if kind=='sha1': digest.update(f"blob {path.stat().st_size}\0".encode())
        for chunk in iter(lambda:f.read(1024*1024),b''): digest.update(chunk)
    return digest.hexdigest()
def payload(split,folder):
    p=folder/(split+'.jsonl')
    need(p.is_file() and not p.is_symlink() and p.stat().st_size<50000 and hashed(p)==PINS[split],'unapproved '+split)
    return [json.loads(line) for line in p.read_text().splitlines()]
def partitions(data):
    seen=set();families={};worlds={};texts={};pairs={}
    for split,rows in data.items():
        for row in rows:
            need(set(row)=={'case_id','family_id','language','observation','source','split','target','world_group'},'fields')
            c,f,w=row['case_id'],row['family_id'],row['world_group']
            need(all(re.fullmatch('[a-f0-9]{20}',i) for i in (c,f,w)) and c not in seen,'case identity');seen.add(c)
            need(row['split']==split and row['source'] in ('authored','core') and row['language'] in ('ru','uk'),'scope')
            target=row['target']
            need(set(target)=={'intent','first_step','rationale','abstain'} and type(target['abstain']) is bool and
                 all(isinstance(target[k],str) and target[k].strip() for k in ('intent','first_step','rationale')),'target')
            for table,key in ((families,f),(worlds,w),(texts,' '.join(row['observation'].lower().split()))):
                need(table.setdefault(key,split)==split,'family/world/text overlap')
            group=pairs.setdefault(f,[]);group.append((row['language'],w))
    need(all(sorted(i[0] for i in p)==['ru','uk'] and len({i[1] for i in p})==1 for p in pairs.values()),'translation pair')
    return families
def cleared(data,receipt,digest):
    # Obtain digest independently from the custodian; a local self-hash is not an independent review.
    need(bool(re.fullmatch('[a-f0-9]{64}',digest or '')) and receipt.is_file() and not receipt.is_symlink()
         and receipt.stat().st_size<20000 and hashed(receipt)==digest,'custodian receipt/hash')
    r=json.loads(receipt.read_bytes()); fam=partitions(data)
    need(set(r)=={'schema','input_sha256','coverage','exclude_families','remaining_reviewed','verdict'} and
         r['schema']=='246-clearance-v1' and r['input_sha256']==PINS and r['verdict']=='cleared_after_exclusions' and
         r['coverage']==['open12','open192','held_out','translations','world_ancestry','semantic_equivalence'],'custodian scope')
    ex=r['exclude_families'];keep=r['remaining_reviewed']
    need(isinstance(ex,list) and isinstance(keep,list) and len(set(ex+keep))==len(ex+keep)
         and set(ex+keep)==set(fam),'custodian coverage')
    # Whole family AND whole source world must be retired; no clipped translations.
    badworld={x['world_group'] for rows in data.values() for x in rows if x['family_id'] in ex}
    out={s:[x for x in rows if x['family_id'] in keep and x['world_group'] not in badworld] for s,rows in data.items()}
    need(len(out['train'])>=32 and len(out['validation'])>=2,'not enough eligible rows')
    partitions(out);return out
def snapshot(path):
    files=json.loads((HERE/'snapshot.json').read_bytes())
    need(path.is_dir() and not path.is_symlink() and {p.name for p in path.iterdir()}==set(files),'original snapshot only')
    for name,(size,h) in files.items():
        f=path/name
        need(f.is_file() and not f.is_symlink() and f.stat().st_size==size and
             hashed(f,'sha1' if len(h)==40 else 'sha256')==h,'snapshot: '+name)
def free_memory():
    avail=int(next(x.split()[1] for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:')))*1024
    # Observe group ceilings at root and each visible ancestor, v1 or v2.
    root=Path('/sys/fs/cgroup')
    for line in Path('/proc/self/cgroup').read_text().splitlines():
        _,controllers,rel=line.split(':',2)
        if controllers and 'memory' not in controllers.split(','): continue
        roots=[root/'memory',root] if controllers else [root]
        for mount in roots:
            path=mount/rel.lstrip('/')
            for base in [mount]+[p for p in (path,*path.parents) if mount in p.parents]:
                upper,used=(('memory.limit_in_bytes','memory.usage_in_bytes') if controllers else ('memory.max','memory.current'))
                a,b=base/upper,base/used
                if a.exists() and b.exists() and a.read_text().strip()!='max':
                    avail=min(avail,max(0,int(a.read_text())-int(b.read_text())))
    return avail
def resources(root):
    need(free_memory()>=32*GIB,'need >=32 GiB available RAM, not total')
    need(shutil.disk_usage(root).free>=2*GIB,'need >=2 GiB free private output disk beyond snapshot')
def versions():
    for k,v in RUNTIME.items(): need(md.version(k).split('+')[0]==v,'runtime '+k)
def build_args():
    p=argparse.ArgumentParser()
    p.add_argument('action',choices=['data','preflight','run'])
    p.add_argument('--data',required=True,type=Path);p.add_argument('--snapshot',type=Path)
    p.add_argument('--review',type=Path);p.add_argument('--review-sha');p.add_argument('--out',type=Path)
    p.add_argument('--resume',action='store_true');p.add_argument('--isolated-local-cpu',action='store_true')
    return p
def main():
    a=build_args().parse_args()
    data={s:payload(s,a.data) for s in PINS};fam=partitions(data)
    if a.action=='data':
        print(canon({'rows':{s:len(x) for s,x in data.items()},'families':{s:sum(v==s for v in fam.values()) for s in data},'source_sha256':PINS,'cleared_for_training':False}));return
    need(a.isolated_local_cpu and a.out and a.out.is_absolute() and ((not a.out.exists() and not a.resume) or (a.resume and a.out.is_dir() and not a.out.stat().st_mode & 0o077)) and not a.out.is_symlink() and
         a.out.parent.is_dir() and not a.out.parent.is_symlink() and not a.out.parent.stat().st_mode & 0o077,'private new output; isolated LOCAL CPU only')
    resources(a.out.parent)
    need(a.review and a.snapshot,'missing review/snapshot')
    data=cleared(data,a.review,a.review_sha);snapshot(a.snapshot);versions()
    if a.action=='preflight': print('preflight passed; no model loaded');return
    import train
    train.run(a,data)
if __name__=='__main__':
    try:main()
    except (ValueError, OSError, RuntimeError, md.PackageNotFoundError) as e:
        print(canon({'status':'blocked_or_incomplete','reason':str(e)}),file=sys.stderr);sys.exit(2)
