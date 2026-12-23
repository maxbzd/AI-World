#!/usr/bin/env python3
"""Hard-stop this process's synthetic CLI child only. Linux; no user save input."""
import argparse,contextlib,json,os,signal,sqlite3,subprocess,time
from pathlib import Path
import endurance as e

def trial(work,binary,pack,seed,pop=48,days=35):
    work.mkdir(mode=0o700)
    src=work/'initial.sqlite'; full=work/'intact.sqlite'; cut=work/'interrupted.sqlite'
    e.native(binary,pack,src,'new','--residents',pop,'--seed',seed);e.copy_db(src,full);e.copy_db(src,cut)
    args=['--parallel',0,'--mind','mock','--days']
    e.native(binary,pack,full,'run',*args,days)
    env={k:v for k,v in os.environ.items() if not k.startswith('AIWORLD_')}
    with e.admission(),subprocess.Popen([str(binary),'run','--pack',str(pack),'--db',str(cut),*map(str,args),str(days)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE) as proc:
        try:
            with contextlib.closing(sqlite3.connect(cut.resolve().as_uri()+'?mode=ro',uri=True)) as reader:
                until=time.monotonic()+300
                while time.monotonic()<until:
                    if proc.poll() is not None:raise RuntimeError('completed before interruption; no trial')
                    now=int(reader.execute("select value from meta where key='now'").fetchone()[0])
                    if now>=7*1440:break
                    time.sleep(.003)
                else:raise TimeoutError('no committed week')
            proc.kill();rc=proc.wait(timeout=10);e.require(rc==-signal.SIGKILL,'not actually killed')
        finally:
            if proc.poll() is None:proc.kill();proc.wait(timeout=10)
    with e.reader(cut) as db:minute=int(db.execute("select value from meta where key='now'").fetchone()[0])
    e.require(minute%1440==0 and 7<=minute//1440<days,'not a usable intermediate checkpoint')
    restored=e.state(cut,seed,pop,minute);pre=e.native(binary,pack,cut,'report','--sample',0)
    e.native(binary,pack,cut,'run',*args,days-minute//1440)
    goal=1440*days;a=e.state(full,seed,pop,goal);b=e.state(cut,seed,pop,goal)
    ad=e.native(binary,pack,full,'report','--sample',0);bd=e.native(binary,pack,cut,'report','--sample',0)
    result={'binary':e.hfile(binary),'seed':seed,'founders':pop,'days':days,'exit':rc,
            'committed_minute':minute,'committed_events':restored['events'],'committed_digest':pre,
            'recovered':b,'uninterrupted':a,'native_digests':[ad,bd],'equal':a==b and ad==bd}
    e.write(work/'crash.json',result);e.require(result['equal'],'resumed world differs');return result
if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--binary',type=Path,required=True);p.add_argument('--pack',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--seed',type=int,required=True);p.add_argument('--lock')
    a=p.parse_args();e.NATIVE_LOCK=a.lock;print(json.dumps(trial(a.output,a.binary.resolve(),a.pack.resolve(),a.seed)))
