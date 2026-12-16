"""Independent checks on *real* synthetic SQLite streams; never accepts a save as input."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import statistics

def run(program, *args):
    # Linux ru_maxrss for that child, not the maximum of the whole suite.
    reader,writer=os.pipe()
    with os.fdopen(reader) as stream:
        child=subprocess.Popen([program,*map(str,args)],stdout=writer)
        os.close(writer)
        output=stream.read()
    _,status,stats=os.wait4(child.pid,0)
    child.returncode=os.waitstatus_to_exitcode(status)
    if child.returncode:
        raise SystemExit(f'{program.name} returned {child.returncode}')
    return output.splitlines(),stats.ru_maxrss

def rows(file):
    with sqlite3.connect(file.as_uri()+'?mode=ro',uri=True) as c:
        return list(c.execute('select seq,t,kind,subject,payload from events order by seq'))

def sha(items):
    return hashlib.sha256(json.dumps(items,separators=(',',':')).encode()).hexdigest()

def check(path,mode):
    events=rows(path)
    records=[(seq,t,json.loads(raw)['record']) for seq,t,kind,subject,raw in events if kind=='hosting']
    assert len(records)==(10 if mode=='plus' else 8), (path,len(records))
    assert len({r['request']['request_id'] for _,_,r in records})==len(records)
    effects=[r['effect'] for _,_,r in records]
    assert sum(x['amount_minor'] for x in effects)==(6000 if mode=='plus' else 3600)
    orders=[x['delivery'] for x in effects if x['delivery']]
    assert [x['state'] for x in orders]==['pending','delivered']
    assert orders[0]['order_id']==orders[1]['order_id']
    assert orders[0]['changed_seq']<orders[1]['changed_seq']
    # Check the TRUE rolling window against individual journal receipts.
    for site in [910,911]:
        load=[]
        for seq,t,row in records:
            r=row['request']
            if r['site_id']!=site:
                continue
            assert seq==r['expected_revision']+1 and t==r['expected_minute']
            action=r['action']
            if action['kind']=='rent':
                cap,until=8,t+1440
            if action['kind']=='upgrade':
                cap=32
            n=row['effect']['served']
            if n:
                assert t<until and n>0
                load.append((t,n))
                assert sum(value for at,value in load if at>t-10)<=cap
    return sha(events)

def main():
    p=argparse.ArgumentParser()
    for key in ['base_binary','off_binary','trial_binary','new_dir']:
        p.add_argument(key,type=Path)
    p.add_argument('seeds',nargs='+',type=int)
    a=p.parse_args()
    if not __debug__ or a.base_binary.read_bytes()==a.off_binary.read_bytes():
        raise SystemExit('independent builds and enabled Python assertions required')
    d=a.new_dir.resolve()
    d.mkdir()
    cases=list(dict.fromkeys(a.seeds))
    assert len(cases)==len(a.seeds)
    base,base_rss=run(a.base_binary,d/'stock',*cases)
    off,off_rss=run(a.off_binary,d/'control',*cases)
    assert len(base)==len(off)==len(cases)
    trials,rss=run(a.trial_binary,d/'branches',*cases)
    traces=[json.loads(line) for line in trials]
    runs=[x for x in traces if 'elapsed_us' in x]
    assert len(runs)==3*len(cases)
    (d/'trace.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in traces if 'elapsed_us' not in x))
    for i,seed in enumerate(cases):
        before=base[i].split()
        after=off[i].split()
        assert before[:-1]==after[:-1] and int(after[0])==seed
        old=d/'stock'/f'{seed}.db'
        journal=sha(rows(old))
        assert journal==sha(rows(d/'control'/f'{seed}.db'))
        # A copy created by the *base* binary, not a reconstructed candidate profile.
        replay,_=run(a.trial_binary,'--legacy',old,d/f'copy-{seed}.db',seed,before[1])
        assert len(replay)==1 and replay[0]=='legacy-ok' and sha(rows(old))==journal
        primary,repeat,upgrade=(check(d/'branches'/f'{seed}-{mode}.db',mode)
                                for mode in ['a','repeat','plus'])
        assert primary==repeat and primary!=upgrade
        x,y,z=runs[3*i:3*i+3]
        assert x['seed']==y['seed']==z['seed']==seed
        assert x['digest']==y['digest']!=z['digest']
        assert x['meter_served']==15 and z['meter_served']==41
        print(json.dumps(dict(seed=seed,base_off_sha=journal,base_events=int(after[2]),
            a_repeat_sha=primary,upgrade_sha=upgrade,base_us=int(before[-1]),off_us=int(after[-1]),
            a_us=x['elapsed_us'],repeat_us=y['elapsed_us'],upgrade_us=z['elapsed_us'],
            a_count=x['events'],plus_count=z['events'],a_hosting=x['hosting'],plus_hosting=z['hosting'])))
    print(json.dumps(dict(seeds=len(cases),base_rss_kib=base_rss,off_rss_kib=off_rss,branches_rss_kib=rss,
                        median_base_us=statistics.median(int(r.split()[-1]) for r in base),
                        median_off_us=statistics.median(int(r.split()[-1]) for r in off),
                        median_trial_us=statistics.median(r['elapsed_us'] for r in runs))))

if __name__=='__main__':
    main()
