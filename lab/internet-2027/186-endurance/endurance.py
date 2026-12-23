#!/usr/bin/env python3
"""Run the real local R6 CLI on invented worlds. Never accepts an existing player save."""
import argparse
import contextlib
import hashlib
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import time

ORDERS = {"events":"seq", "llm_calls":"key", "meta":"key", "sqlite_sequence":"name"}

def require(x, reason):
    if not x: raise ValueError(reason)

def hfile(path):
    with path.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

@contextlib.contextmanager
def reader(path):
    with contextlib.closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        yield db

def copy_db(source, target):
    # Exclusive allocation before SQLite opens it; never overwrite.
    with target.open('xb'): pass
    with reader(source) as src, contextlib.closing(sqlite3.connect(target)) as dst:
        src.backup(dst)

def rows_hash(rows):
    h=hashlib.sha256()
    for row in rows:
        h.update(json.dumps(row,ensure_ascii=False,separators=(',',':')).encode()+b'\n')
    return h.hexdigest()

def state(path,seed,pop,minute):
    with reader(path) as db:
        require(db.execute('PRAGMA quick_check').fetchall()==[('ok',)],'database check')
        tables={t for t, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        require(tables==set(ORDERS),'unknown or missing table; no partial restore')
        first=db.execute('select t,payload from events where seq=1').fetchone()
        require(first is not None, 'empty journal')
        t,p=first; h=json.loads(p)
        require((h.get('type'),h.get('seed'),h.get('residents'),h.get('start'),t)==('world_created',seed,pop,0,0),'wrong world')
        require(db.execute("select value from meta where key='now'").fetchone()==(str(minute),),'wrong minute')
        n,hi,lo=db.execute('select count(*),max(seq),min(seq) from events').fetchone()
        require(lo==1 and hi==n and db.execute("select seq from sqlite_sequence where name='events'").fetchone()==(n,), 'missing journal row')
        # R6's raw CLI report replays payloads. Healthy SQLite plus matching bytes
        # alone does not prove the denormalized kind or decision owner is correct.
        if db.execute("SELECT 1 FROM events WHERE NOT json_valid(payload) LIMIT 1").fetchone():
            raise ValueError('malformed event payload')
        if db.execute("""SELECT 1 FROM events WHERE kind IS NOT json_extract(payload,'$.type')
                       OR (kind IN ('born','reflected','action_resolved','effects','died','payday')
                           AND subject IS NOT json_extract(payload,'$.id')) LIMIT 1""").fetchone():
            raise ValueError('inconsistent indexed event or owner')
        counts=dict(db.execute('select kind,count(*) from events group by kind'))
        require(counts.get('world_created')==1 and counts.get('born',0)>=pop and (minute==0 or counts.get('action_resolved',0)>0),'missing lives or activity')
        schema=rows_hash(db.execute('select type,name,tbl_name,sql from sqlite_master order by type,name'))
        digests={k:rows_hash(db.execute(f'SELECT * FROM {k} ORDER BY {v}')) for k,v in ORDERS.items()}
        return dict(minute=minute,events=n,kind_counts=counts,sha256=digests,schema_sha256=schema)

NATIVE_LOCK = None

@contextlib.contextmanager
def admission():
    if NATIVE_LOCK is None:
        yield
    else:
        # Block only for this native process, releasing before the next reader or stage.
        with open(NATIVE_LOCK,'a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            yield

def native(binary,pack,db,cmd,*args,fail=False):
    env={k:v for k,v in os.environ.items() if not k.startswith('AIWORLD_')}
    with admission():
        t=time.perf_counter()
        p=subprocess.run([str(binary),cmd,'--db',str(db),'--pack',str(pack),*map(str,args)],
                     env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=3600)
    if fail:
        require(p.returncode!=0,'native reader silently accepted damaged test copy')
        require('corrupt event payload' in p.stderr.decode('utf-8','replace').lower() or
                'expected value' in p.stderr.decode('utf-8','replace').lower(),
                'nonzero exit for a different reason, not a damaged world')
        return p.returncode
    if p.returncode: raise RuntimeError(f'{cmd} exit={p.returncode}: '+p.stderr.decode('utf-8','replace')[-800:])
    txt=p.stdout.decode('utf-8')
    if cmd=='report':
        m=re.search(r'Слепок состояния:\s*([0-9a-f]{16})',txt)
        require(m,'native digest missing')
        return m.group(1)
    return round(time.perf_counter()-t,3)

def write(p, payload):
    with p.open('x') as f: json.dump(payload,f,ensure_ascii=False,sort_keys=True,indent=2); f.write('\n')

def campaign(directory,binary,pack,seed,pop,parts,updates=()):
    require(all(x>0 for x in parts) and len(parts)>=2 and pop>0,'invalid campaign')
    require(len(updates)<=len(parts)-1,'more update readers than checkpoints')
    directory.mkdir(mode=0o700) # New only. Stop if another run already exists.
    old=directory/'initial.sqlite'
    sha=hfile(binary)
    binaries=[binary,*updates]
    cfg={'seed':seed,'founders':pop,'parts':parts,'primary_native_sha256':sha,
         'update_native_sha256':[hfile(b) for b in updates],'pack_files':{os.path.relpath(p,pack):hfile(p) for p in sorted([*pack.iterdir(),pack.parent/'migration.toml',pack.parent/'start_cities.toml']) if p.is_file()}}
    require(len({sha,*cfg['update_native_sha256']})==len(binaries),'update binaries must differ')
    write(directory/'inputs.json',cfg)
    native(binary,pack,old,'new','--seed',seed,'--residents',pop)
    start=state(old,seed,pop,0); good=native(binary,pack,old,'report','--sample',0)
    bad=directory/'damaged-test.sqlite'; copy_db(old,bad)
    # Alter only this freshly generated, disposable world. Never try to repair an input save.
    with contextlib.closing(sqlite3.connect(bad)) as db:
        db.execute("update events set payload='invalid test record' where seq=1"); db.commit()
    try: state(bad,seed,pop,0)
    except (ValueError,sqlite3.Error): pass
    else: raise ValueError('invalid header accepted')
    refused=native(binary,pack,bad,'report','--sample',0,fail=True)
    require(state(old,seed,pop,0)==start and native(binary,pack,old,'report','--sample',0)==good,'negative control changed original')
    a=directory/'continuous.sqlite'; b=directory/'segmented.sqlite'
    copy_db(old,a);copy_db(old,b)
    runargs=['--parallel',0,'--mind','mock','--days']
    # The control must not be restarted across the requested interval.
    continuous_s=native(binary,pack,a,'run',*runargs,sum(parts))
    expected=state(a,seed,pop,1440*sum(parts)); ed=native(binary,pack,a,'report','--sample',0)
    write(directory/'continuous.json',dict(**expected,native_digest=ed,seconds=continuous_s,bytes=a.stat().st_size))
    stops=[]; day=0
    for i,n in enumerate(parts):
        exe=binaries[min(i,len(binaries)-1)]
        seconds=native(exe,pack,b,'run',*runargs,n);day+=n
        snap=state(b,seed,pop,day*1440); digest=native(exe,pack,b,'report','--sample',0)
        clone=directory/f'checkpoint-{day}.sqlite'
        copy_db(b,clone)
        require(state(clone,seed,pop,day*1440)==snap,'snapshot changed data')
        next_exe=binaries[min(i+1,len(binaries)-1)]
        require(native(next_exe,pack,clone,'report','--sample',0)==digest,'checkpoint replay mismatch')
        # report must not alter any logical content (including cache).
        require(state(clone,seed,pop,day*1440)==snap,'reader changed data')
        point=dict(**snap,day=day,native_digest=digest,bytes=clone.stat().st_size,run_seconds=seconds,
                   native_sha256=hfile(exe),reopen_native_sha256=hfile(next_exe))
        write(directory/f'day-{day}.json',point);stops.append(point)
        # All original checkpoints stay immutable; play only a new SQLite copy.
        if i+1<len(parts):
            b=directory/f'working-{day}.sqlite';copy_db(clone,b)
    final=state(clone,seed,pop,day*1440)
    result=dict(**cfg,days=day,continuous_seconds=continuous_s,split_run_seconds=sum(s['run_seconds'] for s in stops),
                continuous=expected,segmented=final,checkpoints=[{k:v for k,v in s.items() if k!='kind_counts'} for s in stops],
                negative_reader_exit=refused,initial_digest=good,continuous_digest=ed,segmented_digest=digest,
                journal_equal=expected['sha256']['events']==final['sha256']['events'],
                pass_all=expected==final and ed==digest,end_db_bytes=a.stat().st_size)
    write(directory/'result.json',result)
    require(result['pass_all'],'continuation differs; see result.json and checkpoints')
    return result

if __name__=='__main__':
    ap=argparse.ArgumentParser(__doc__);ap.add_argument('--binary',required=True,type=Path)
    ap.add_argument('--update',action='append',default=[],type=Path);ap.add_argument('--pack',required=True,type=Path)
    ap.add_argument('--output',required=True,type=Path);ap.add_argument('--seed',type=int,required=True)
    ap.add_argument('--residents',type=int,required=True);ap.add_argument('--parts',nargs='+',type=int,required=True)
    ap.add_argument('--lock',help='Shared POSIX advisory lock for individual native stages'); a=ap.parse_args();NATIVE_LOCK=a.lock
    r=campaign(a.output,a.binary.resolve(),a.pack.resolve(),a.seed,a.residents,a.parts,[x.resolve() for x in a.update])
    print(json.dumps({k:r[k] for k in ('pass_all','seed','founders','days','continuous_digest','end_db_bytes')}))
