#!/usr/bin/env python3
"""Restartable *experiment*, not a new game service. Immutable steps on durable storage."""
import argparse, contextlib, fcntl, json, os, shutil, tempfile, time
from pathlib import Path
import endurance as e

def save(path,data):
    # Stage markers are published only after all evidence is complete.
    fd,tmp=tempfile.mkstemp(prefix='.mark-',dir=path.parent)
    with os.fdopen(fd,'w') as f:json.dump(data,f,ensure_ascii=False,sort_keys=True,indent=2);f.flush();os.fsync(f.fileno())
    try:os.link(tmp,path)
    finally:os.unlink(tmp)
def read(p):return json.loads(p.read_text())

def phase(root,binary,pack,seed,pop,parts,index):
    e.require(parts and all(x>0 for x in parts) and len(parts)>=2 and 0<=index<=len(parts),'bad phases')
    cfg={'seed':seed,'residents':pop,'days':parts,'base_binary_sha256':e.hfile(binary),
         'pack_inputs':{os.path.relpath(p,pack):e.hfile(p) for p in sorted([*pack.iterdir(),pack.parent/'migration.toml',pack.parent/'start_cities.toml']) if p.is_file()}}
    marker=root/'configuration.json'
    if not root.exists():
        if index!=0:raise ValueError('must begin with continuous run')
        root.mkdir(mode=0o700)
        save(marker,cfg)
    e.require(read(marker)==cfg,'configuration mismatch')
    with open(root/'.study.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        final=root/f'phase-{index}.json'
        if final.exists():raise ValueError('phase already published; use the next stage')
        if index>0:
            prev=read(root/f'phase-{index-1}.json')
            if index==1:source=root/'genesis.sqlite'; minute=0
            else:source=root/f'phase-{index-1}.sqlite';minute=1440*sum(parts[:index-1])
            original=e.state(source,seed,pop,minute)
            expect=prev['genesis'] if index==1 else prev['state']
            e.require(original==expect,'source checkpoint differs from published proof')
        else:
            source=root/'genesis.sqlite'
            if not source.exists():e.native(binary,pack,source,'new','--seed',seed,'--residents',pop)
            original=e.state(source,seed,pop,0)
        # Do not replace a file from a failed attempt. Its clock cannot turn a
        # resumed process into an uninterrupted control. Retry from source.
        stage=Path(tempfile.mkdtemp(prefix=f'work-{index}-',dir=root));active=stage/'active.sqlite'
        e.copy_db(source,active)
        n=sum(parts) if index==0 else parts[index-1]
        seconds=e.native(binary,pack,active,'run','--mind','mock','--parallel',0,'--days',n)
        at=sum(parts) if index==0 else sum(parts[:index])
        state=e.state(active,seed,pop,at*1440);digest=e.native(binary,pack,active,'report','--sample',0)
        target=root/f'phase-{index}.sqlite'
        if target.exists():
            e.require(e.state(target,seed,pop,at*1440)==state,'unmarked checkpoint conflicts; preserve for diagnosis')
        else:e.copy_db(active,target)
        e.require(e.state(target,seed,pop,at*1440)==state and e.native(binary,pack,target,'report','--sample',0)==digest,'backup differs')
        evidence={'day':at,'native_sha256':cfg['base_binary_sha256'],'seed':seed,'founders':pop,'seconds_in_run':seconds,'state':state,'native_digest':digest,'bytes':target.stat().st_size}
        if index==0:evidence['genesis']=original
        if index==len(parts):
            goal=read(root/'phase-0.json');evidence['equal']=(goal['state']==state and goal['native_digest']==digest)
        save(final,evidence)
        # Only this invocation's disposable working copy, now verified against the checkpoint.
        shutil.rmtree(stage)
        if index==len(parts):e.require(evidence['equal'],'full continuation differs')
        print(json.dumps({k:evidence[k] for k in ('day','seed','native_digest','bytes','seconds_in_run')},ensure_ascii=False),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--binary',type=Path,required=True);p.add_argument('--pack',type=Path,required=True);p.add_argument('--seed',type=int,required=True);p.add_argument('--residents',type=int,required=True);p.add_argument('--parts',nargs='+',type=int,required=True);p.add_argument('--stage',type=int,required=True)
    a=p.parse_args();phase(a.output,a.binary.resolve(),a.pack.resolve(),a.seed,a.residents,a.parts,a.stage)
