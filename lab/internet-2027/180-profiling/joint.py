"""Stage the real #72 B core change in a NEW scratch tree; check real DBs with #99.
The W desktop server branch and the January UI are not exercised by this command.
The caller fetches exact pins beforehand. Never writes to the repo being reviewed.
"""
import argparse, hashlib, importlib.util, json, os, pathlib, shutil, sqlite3, subprocess, tempfile
P72='12c5fc548ab88b8597c20aae3fb4c2d23908d6be'
P99='250baa6dfe6281b90267d5b0e2422ade726ba0bd'
B72='78bc06c9cbba4262da5779f2cea009d3ed2d3746'

def git(root,*args):
    return subprocess.check_output(['git','-C',str(root),*args])
def view(root,sha,path):
    return git(root,'show',f'{sha}:{path}').decode()
def section(txt,start,end):
    if txt.count(start)!=1: raise ValueError(f'nonunique marker {start}')
    i=txt.index(start);return txt[i:txt.index(end,i)]
def stage(src,out):
    if out.exists(): raise ValueError('output exists')
    if git(src,'status','--porcelain','--untracked-files=no').strip(): raise ValueError('tracked changes in input')
    out.mkdir(parents=True)
    # Only selected tracked files already present in this checkout are copied.
    # Full Desktop assets are deliberately unnecessary for this core-only joint.
    for f in git(src,'ls-files','-z').decode().split('\0'):
        p=src/f
        if not p.is_file(): continue
        if f.split('/')[0] not in {'Cargo.toml','Cargo.lock','providers.toml','app','core','server','data','lab','.cargo'}: continue
        if f.startswith(('app/ui/','data/world/research/','lab/internet-2027/')): continue
        t=out/f;t.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,t)
    f='core/src/world.rs'; p=out/f; text=p.read_text()
    before=section(view(src,B72,f),'        let mut nearby: Vec<NearbyView>', '        let mut owns:')
    after=section(view(src,P72,f),'        // The rank is closeness DESC', '        let mut owns:')
    if text.count(before)!=1: raise ValueError('unable to isolate #72 B exactly')
    p.write_text(text.replace(before,after))
    (out/'core/tests/nearby.rs').write_text(view(src,P72,'core/tests/nearby.rs'))
    for sha,path,dest in [(P99,'lab/internet-2027/99-baseline/desktop.py','reader99.py'),(P72,'lab/world-v6/72-speed/verify.py','verify72.py')]:
        (out/dest).write_text(view(src,sha,path))
    print(json.dumps(dict(candidate=git(src,'rev-parse','HEAD').decode().strip(),speed=P72,january=P99,
        selected='B core only',diff_sha256=hashlib.sha256(after.encode()).hexdigest())))
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def check(tree,stock,joint):
    reader=load('reader99',tree/'reader99.py'); checker=load('verify72',tree/'verify72.py')
    with tempfile.TemporaryDirectory() as td:
        d=pathlib.Path(td); original=d/'base.db'
        def run(bin,args,fast=False):
            env={k:v for k,v in os.environ.items() if not k.startswith('AIWORLD_')}
            env['AIWORLD_PROFILE180']='1' if fast else '0'
            subprocess.run([str(bin.resolve()),*map(str,args)],cwd=tree,env=env,check=True,stdout=subprocess.DEVNULL,timeout=180)
        run(stock,['new','--db',original,'--residents',150,'--seed',180072])
        run(stock,['run','--db',original,'--days',7])
        keys=['stock','B_OFF','B_ON']; group={}; proofs={}
        for label,exe in zip(keys,[stock,joint,joint]):
            folder=d/label; folder.mkdir();db=folder/'world.db';shutil.copyfile(original,db)
            run(exe,['run','--db',db,'--days',7],label=='B_ON')
            now,rows=reader.journal(folder)
            dec=[r for r in rows if r[2] in {'reflected','action_resolved'}]
            if now!=14*1440 or not dec: raise ValueError('wrong clock/missing decisions')
            proof=dict(events=len(rows),decisions=len(dec),now=now,raw_sha=reader.sha(rows),decision_sha=reader.sha(dec))
            group[label]={'proof':proof};proofs[label]=proof
        checker.equal({'month':group},{'month'},keys)
        db=d/'B_ON'/'world.db'
        with sqlite3.connect(db) as con:
            con.execute("update events set t=t+1 where seq=(select min(seq) from events where kind='reflected')")
        _,rows=reader.journal(d/'B_ON')
        group['B_ON']={'proof':{**group['B_ON']['proof'],'raw_sha':reader.sha(rows)}}
        try: checker.equal({'month':group},{'month'},keys)
        except ValueError: pass
        else: raise ValueError('negative control accepted')
        print(json.dumps(dict(seed=180072,proof=proofs,negative='single changed minute rejected',scope='real core B + journal reader; not W Desktop or January acceptance')))
if __name__=='__main__':
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='cmd',required=True)
    s=sub.add_parser('stage');s.add_argument('source',type=pathlib.Path);s.add_argument('out',type=pathlib.Path)
    c=sub.add_parser('check')
    for k in ('tree','stock','joint'): c.add_argument(k,type=pathlib.Path)
    a=p.parse_args()
    if a.cmd=='stage': stage(a.source.resolve(),a.out.resolve())
    else: check(a.tree.resolve(),a.stock.resolve(),a.joint.resolve())
