"""Linux/Python stdlib. Each call either emits a complete case or exits nonzero."""
import argparse
import hashlib
import json
import math
import os
import pathlib
import resource
import shutil
import sqlite3
import subprocess
import tempfile
import time

DAYS = 31
KINDS = {'action_resolved', 'reflected'}

def digest(db):
    # Read the committed DB only after all writers have exited and closed WAL.
    c = sqlite3.connect(f'{db.resolve().as_uri()}?mode=ro', uri=True)
    try:
        if c.execute('pragma quick_check').fetchone() != ('ok',):
            raise ValueError('invalid database')
        full, dec = hashlib.sha256(), hashlib.sha256()
        counts, sample = {}, None
        prev = 0
        for row in c.execute('select seq,t,kind,subject,payload from events order by seq'):
            seq,t,kind,subject,raw = row
            if seq!=prev+1: raise ValueError('gap in event sequence')
            prev=seq
            payload=json.loads(raw)
            if payload.get('type')!=kind: raise ValueError('journal kind/payload mismatch')
            if kind in KINDS and payload.get('id')!=subject: raise ValueError('decision owner mismatch')
            encoded = json.dumps(row, ensure_ascii=False, separators=(',', ':')).encode()
            packet = len(encoded).to_bytes(8,'big') + encoded
            full.update(packet)
            counts[kind] = counts.get(kind, 0) + 1
            if kind in KINDS: dec.update(packet)
            if sample is None and kind == 'action_resolved':
                action = payload
                for a in action['actions']:
                    if a['ok'] and a['effects']:
                        sample = dict(seq=seq,t=t,subject=subject,intent=action['intent'],
                                      effects=a['effects'][:1])
                        break
        now = int(c.execute("select value from meta where key='now'").fetchone()[0])
        return dict(events=full.hexdigest(), decisions=dec.hexdigest(), kinds=counts,
                    now=now, db_bytes=db.stat().st_size, sample=sample)
    finally:
        c.close()

def quant(vals,p):
    return sorted(vals)[math.ceil(len(vals)*p)-1]

def logical(state):
    return {k:state[k] for k in ('events','decisions','kinds','now')}

def require_equal(states):
    if not states or any(logical(x)!=logical(states[0]) for x in states[1:]):
        raise ValueError('journal/decisions/clock differ')

def main():
    p=argparse.ArgumentParser()
    for name in ('stock','candidate','bench'):
        p.add_argument('--'+name,required=True,type=pathlib.Path)
    p.add_argument('--people',required=True,type=int,choices=[150,500,1000,3000])
    p.add_argument('--seed',required=True,type=int)
    p.add_argument('--mode',required=True,choices=['month','daily','restart','constrained','old','repeat'])
    p.add_argument('--scratch',type=pathlib.Path,required=True)
    p.add_argument('--short-days',type=int,choices=range(2,32),default=31)
    p.add_argument('--allow-3000',action='store_true')
    a=p.parse_args()
    if a.people==3000 and not a.allow_3000: p.error('3000 requires explicit preflight approval')
    if a.people==3000 and shutil.disk_usage(a.scratch).free<2<<30: p.error('3000: scratch below 2 GiB')
    if shutil.disk_usage(a.scratch).free<220<<20: p.error('scratch below 220 MiB')
    def proc(program,cmd,fast=False,timed=False):
        env={k:v for k,v in os.environ.items() if not k.startswith('AIWORLD_')}
        env.update(AIWORLD_PROFILE180='1' if fast else '0',AIWORLD_PROFILE180_TIMINGS='1' if timed else '0')
        def limit():
            if a.mode=='constrained':
                os.sched_setaffinity(0,{min(os.sched_getaffinity(0))})
                resource.setrlimit(resource.RLIMIT_AS,(384<<20,384<<20))
        start=time.monotonic_ns()
        r=subprocess.run([str(program.resolve()),*map(str,cmd)],capture_output=True,text=True,
                         env=env,timeout=600,preexec_fn=limit if a.mode=='constrained' else None)
        elapsed=(time.monotonic_ns()-start)//1000
        if r.returncode: raise RuntimeError(f'{program.name} {r.returncode}: {r.stderr[-1400:]}')
        return elapsed,r.stdout
    with tempfile.TemporaryDirectory(prefix='lab180-',dir=a.scratch) as td:
        t=pathlib.Path(td); orig=t/'initial.db'; db=t/'sample.db'
        (t/'.profiling180-disposable').write_text('disposable\n')
        create_us,_=proc(a.stock,['new','--db',orig,'--residents',a.people,'--seed',a.seed])
        if a.mode=='old':
            proc(a.stock,['run','--db',orig,'--days',14,'--parallel',5])
        variants = ['stock','off','on'] if a.mode=='month' else ['off','on']
        if a.mode=='repeat': variants=['off','on','on_repeat','off_repeat']
        if a.seed%2==0: variants=list(reversed(variants))
        runs={}; states=[]
        for label in variants:
            # Previous process has closed DB. Use a new filename/directory per variant
            # to avoid any stale WAL, SHM or journal even after abnormal shutdown.
            target=t/label; target.mkdir(); (target/'.profiling180-disposable').write_text('disposable\n')
            db=target/'sample.db'
            shutil.copyfile(orig,db)
            fast=label.startswith('on'); parts=[]
            if a.mode=='month':
                us,_=proc(a.stock if label=='stock' else a.candidate,['run','--db',db,'--months',1,'--parallel',5],fast)
                result={'month_wall_us':us}
            else:
                days=a.short_days
                spans=[days] if a.mode!='restart' else [days//2,days-days//2]
                for d in spans:
                    wall,stdout=proc(a.bench,['--db',db,'--seed',a.seed,'--people',a.people,'--days',d,'--measure'],fast)
                    rows=[json.loads(l) for l in stdout.splitlines() if l]
                    if len(rows)!=d+2 or rows[0]['phase']!='open' or rows[-1]['phase']!='final' or rows[0]['enabled']!=fast:
                        raise ValueError('missing phase or wrong runtime switch')
                    ds=rows[1:-1]
                    if [v['day'] for v in ds]!=list(range(1,d+1)): raise ValueError('missing day')
                    parts.append({'open':rows[0],'days':ds,'final':rows[-1],'wall_us':wall})
                daily=[r for part in parts for r in part['days']]
                durations=[v['us'] for v in daily]
                result={'parts':parts,'n_days':len(daily),'total_day_us':sum(durations),
                        'p50_day_us':quant(durations,.5),'p95_day_us':quant(durations,.95)}
            end=digest(db); states.append(end)
            if not all(end['kinds'].get(k,0)>0 for k in KINDS) or end['sample'] is None: raise ValueError('no in-game decisions/effects')
            if parts:
                for segment in parts:
                    # A successful pair cannot rely on two empty/untimed paths.
                    if any(segment['final']['stages'][s]['calls']<=0 for s in
                           ('decision','judge','journal_append','feed','inbox','threads')):
                        raise ValueError('unmeasured critical stage')
                    if (segment['final']['stages']['prefetch']['calls']==0)!=fast:
                        raise ValueError('speculation guard not exercised')
            result['state']=end
            # Delete only temporary databases produced by this run; TemporaryDirectory
            # removes the rest even on error. Never accepts caller-supplied saves.
            db.unlink()
            runs[label]=result
        out=dict(seed=a.seed,people=a.people,mode=a.mode,create_us=create_us,runs=runs)
        try:
            require_equal(states)
            if parts and len({r['parts'][-1]['final']['digest'] for r in runs.values()})!=1:
                raise ValueError('replayed state differs')
            expected=(DAYS if a.mode=='month' else a.short_days)+(14 if a.mode=='old' else 0)
            if states[0]['now']!=1440*expected: raise ValueError('clock did not reach target')
        except ValueError as ex:
            print(json.dumps({**out,'status':'DIFF','error':str(ex)},ensure_ascii=False))
            raise
        print(json.dumps({**out,'status':'equal'},ensure_ascii=False))
if __name__=='__main__': main()
