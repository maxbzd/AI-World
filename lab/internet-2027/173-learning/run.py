#!/usr/bin/env python3
"""Real offline R6 owner path. Run from repository root; no direct DB writes."""
import argparse, hashlib, json, os, sys, sqlite3, subprocess, tempfile, time
from pathlib import Path
ap=argparse.ArgumentParser()
ap.add_argument('--stock',required=True,type=Path);ap.add_argument('--runtime',required=True,type=Path,help='rebuilt unmodified-entry-point aiworld from the candidate');ap.add_argument('--candidate',required=True,type=Path)
ap.add_argument('--seeds',nargs='+',type=int,default=[173001]);ap.add_argument('--keep',type=Path)
ap.add_argument('--lanes',nargs='+',default=['base','aa','off','control','lesson','repeat'])
A=ap.parse_args();stock,engine,cli=map(lambda p:str(p.resolve()),[A.stock,A.runtime,A.candidate])
rss=[]
def run(argv):
    cmd=[str(x) for x in argv]
    if hasattr(os,"wait4") and sys.platform.startswith("linux"):
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            with subprocess.Popen(cmd,stdout=out,stderr=err) as proc:
                _,status,usage=os.wait4(proc.pid,0);proc.returncode=os.waitstatus_to_exitcode(status)
                rss.append(usage.ru_maxrss);out.seek(0);err.seek(0)
                if proc.returncode:raise RuntimeError(err.read().decode().strip()[:250])
                return out.read().decode()
    p=subprocess.run(cmd,text=True,capture_output=True)
    if p.returncode:raise RuntimeError(p.stderr.strip()[:250])
    return p.stdout
def metrics(db):
    c=sqlite3.connect(f'file:{db}?mode=ro',uri=True);rows=list(c.execute('select seq,t,kind,subject,payload from events order by seq'))
    meetings=ok=free=cash=0; h=hashlib.sha256(); actions=[]
    for row in rows:
        h.update((json.dumps(row,ensure_ascii=False)+'\n').encode())
        e=json.loads(row[-1])
        for a in e.get('actions',[]):
            if a['ok']:
                ok+=1
                if a['primitive'].get('kind')=='meet': meetings+=1
                if e.get('intent')!='Практикум №173' and a['primitive'].get('kind')=='leisure':free+=a['minutes']
                if e.get('intent')=='Практикум №173':
                    cash+=sum(d.get('amount',0) for _,d in a['effects'] if d['type']=='cash')
                    actions.append([row[0],a['primitive'].get('kind'),a['minutes']])
    c.close();return dict(events=len(rows),sha256=h.hexdigest(),meetings=meetings,ordinary_leisure_min=free,all_ok=ok,tuition_minor=-cash,owner_actions=actions)
def trial(path,seed,lane):
    rss.clear();db=path/f'{seed}-{lane}.db';runtime=stock if lane in ('base','aa') else engine
    run([runtime,'new','--db',db,'--seed',seed,'--residents',16])
    c=sqlite3.connect(f'file:{db}?mode=ro',uri=True)
    born=[json.loads(x) for x, in c.execute("select payload from events where kind='born' order by seq")]
    actors=[b['id'] for b in born if b['born']<=-19*365*1440 and b['cash_minor']>=20000]
    c.close();learner,teacher=actors[:2]
    def call(*args):return json.loads(run([cli,'--db',db,*args]))
    samples=[];errors=[]; seq={}; minutes={}; rejected=0; scan_sec=0
    do=lane in ['control','lesson','repeat']; source=lane!='control'
    def cmd(name,actor,op,negative=False):
        nonlocal rejected
        key,revision,at=call('status')
        args=['act',key,revision,at,actor,name,json.dumps(op,separators=(',',':'))]
        try:r=call(*args)
        except RuntimeError as err:
            if call('status')[1:]!=[revision,at]:raise AssertionError("refusal wrote")
            if negative: rejected+=1
            else:errors.append([name,str(err)])
            return None
        if negative: raise AssertionError('invalid accepted '+name)
        assert call(*args)==r and call('status')[1]==r['seq']
        samples.append(r);seq[name]=r['seq'];minutes[actor]=minutes.get(actor,0)+r['minutes'];return r
    if lane=='off':assert call('status')[0] is None
    if do:
        key,_,_=call('enable')
        cmd('intro',teacher,dict(op='introduce',learner=learner,sourced=source))
        cmd('lesson',learner,dict(op='enroll',peer=teacher,sourced=source,origin=seq['intro']))
        if 'lesson' in seq:
            l=seq['lesson']
            cmd('foreign',actors[2],dict(op='apply',lesson=l,case=4,seen=None),True)
            cmd('busy',learner,dict(op='apply',lesson=l,case=4,seen=None),True)
    start=time.monotonic();previous=0
    for day in [1,30,180]:
        run([runtime,'run','--db',db,'--days',day-previous,'--mind','mock','--parallel',0]);previous=day
        if do and 'lesson' in seq:
            l=seq['lesson'];case=4
            cmd(f'at-{day}',learner,dict(op='apply',lesson=l,case=case,seen=seq.get('counter') if day==30 else None))
            if day==1 and 'at-1' in seq:
                if source:
                    cmd('unclear',teacher,dict(op='counter',lesson=l,case=0),True)
                    cmd('counter',teacher,dict(op='counter',lesson=l,case=2))
                else:cmd('check',teacher,dict(op='check_in',lesson=l))
        if lane=='off':assert call('status')[0] is None
    elapsed=time.monotonic()-start
    if do:
        t=time.monotonic();assert call('view',key,actors[2])==[]
        mine=call('view',key,learner); peer=call('view',key,teacher);scan_sec=time.monotonic()-t
        assert all('attempt' not in x for x in peer if 'shared' in x)
    return dict(db_bytes=db.stat().st_size,max_child_rss_kib=max(rss,default=None),seed=seed,lane=lane,learner=learner,teacher=teacher,seconds=round(elapsed,3),three_final_views_sec=round(scan_sec,3),minutes=minutes,rejected=rejected,samples=samples,errors=errors,**metrics(db))
def main(path):
    for seed in A.seeds:
        rows={}
        for lane in A.lanes:
            row=trial(path,seed,lane); print(json.dumps(row,ensure_ascii=False),flush=True);rows[lane]=row
            if not A.keep: (path/f'{seed}-{lane}.db').unlink()
        if set(['aa','off','base'])<=rows.keys():assert len({rows[l]['sha256'] for l in ['base','aa','off']})==1
        if set(['lesson','repeat'])<=rows.keys():assert rows['lesson']['sha256']==rows['repeat']['sha256']
        if set(['lesson','control'])<=rows.keys() and not rows['lesson']['errors'] and not rows['control']['errors']:
            assert rows['lesson']['minutes']==rows['control']['minutes'], 'unequal assigned time budget'
if A.keep:A.keep.mkdir(parents=True,exist_ok=True);main(A.keep)
else:
    with tempfile.TemporaryDirectory(prefix='learning173-') as work:main(Path(work))
