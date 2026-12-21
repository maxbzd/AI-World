#!/usr/bin/env python3
"""Drive the real R6 executable and storage commands on private generated worlds."""
import argparse, contextlib, hashlib, json, os, shutil, sqlite3, subprocess, sys, tempfile, time, zipfile
from pathlib import Path

def run(argv, *, ok=True, env=None, preexec_fn=None):
    r = subprocess.run(list(map(str, argv)), capture_output=True, text=True,
                       timeout=600, env=env, preexec_fn=preexec_fn)
    if (r.returncode == 0) != ok:
        raise RuntimeError(f'{argv[0]} exit={r.returncode}, expected success={ok}: {r.stderr[-1400:]}')
    return r.stdout

def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def same(x, y, msg):
    if x != y:
        raise RuntimeError(msg)

def rows(p):
    with contextlib.closing(sqlite3.connect(p.absolute().as_uri()+'?mode=ro', uri=True)) as c:
        h = hashlib.sha256()
        # Events, cache, clock and ALL extension rows, rather than only wallet total.
        for name, in c.execute("SELECT name FROM sqlite_schema WHERE type='table' ORDER BY name"):
            q = '"' + name.replace('"', '""') + '"'
            for row in c.execute('SELECT * FROM '+q+' ORDER BY '+','.join(str(i+1) for i in range(len(c.execute('SELECT * FROM '+q+' LIMIT 0').description)))):
                h.update((json.dumps([name,*row], ensure_ascii=False, default=lambda x: {'blob':x.hex()})+'\n').encode())
        return h.hexdigest()

def campaign(a, seed, d):
    d.mkdir()
    source, archive, restored = (d/k for k in ('base.db','private.r6','restored.db'))
    cli = lambda *args, **kw: run([a.bin,*args,'--pack',a.pack], **kw)
    owner = lambda *args, **kw: run([sys.executable,a.script,*args,'--checker',a.checker,'--pack',a.pack], **kw)
    check = lambda path, *args, **kw: json.loads(run([a.checker,'--db',path,'--pack',a.pack,*args], **kw))
    cli('new','--db',source,'--residents',str(a.residents),'--seed',str(seed))
    cli('run','--db',source,'--days',str(a.days),'--mind','mock')
    raw = rows(source)
    with contextlib.closing(sqlite3.connect(source)) as c:
        c.execute('PRAGMA journal_mode=WAL')
        c.execute("CREATE TABLE lab181_extension(id INTEGER PRIMARY KEY, v BLOB)")
        c.execute("INSERT INTO lab181_extension VALUES(1,?)",(b'fictional-private-rights',))
        c.commit()
        canonical = rows(source)
        b = json.loads(owner('create',source,archive))
        same(rows(source),canonical,'backup changed source')
        # A later change in source must not alter the already published archive.
        c.execute("UPDATE lab181_extension SET v=? WHERE id=1",(b'revoked-after-backup',))
        c.commit()
    t=time.perf_counter()
    r=json.loads(owner('restore',archive,restored,'--sha256',b['archive_sha256']))
    restore_ms=round((time.perf_counter()-t)*1000,2)
    same(b['replay'],r['replay'],'strict replay')
    same(rows(restored),canonical,'whole SQLite snapshot including committed WAL')
    same(b['archive_sha256'],digest(archive),'published hash')
    same(archive.stat().st_mode & 0o077,0,'archive permissions')
    same(restored.stat().st_mode & 0o077,0,'database permissions')
    saved=digest(archive)
    # A per-process regular-file size ceiling exercises actual write errors
    # without consuming free space outside this generated fixture.
    if os.name == 'posix':
        import resource, signal
        def write_cap():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (8192,8192))
        owner('restore',archive,d/'out-of-room.db','--sha256',saved,ok=False,preexec_fn=write_cap)
        same((d/'out-of-room.db').exists(),False,'bounded write failure published')
    # Kill a separate owner operation immediately before its atomic publish;
    # the input and final path remain intact; retry through the normal CLI below.
    fault = ('import os,runpy,sys; m=runpy.run_path(sys.argv[1]); '
             'm["restore"].__globals__["publish"]=lambda *_:os._exit(25); '
             'sys.argv=sys.argv[1:];m["main"]()')
    killed = subprocess.run([sys.executable,'-c',fault,str(a.script),'restore',str(archive),str(d/'interrupted.db'),
                             '--sha256',saved,'--pack',str(a.pack),'--checker',str(a.checker)],timeout=600)
    same(killed.returncode,25,'not interrupted at publication')
    same((d/'interrupted.db').exists(),False,'partial restore published')
    owner('restore',archive,d/'interrupted.db','--sha256',saved)
    same(rows(d/'interrupted.db'),canonical,'restore after interrupted publication')
    owner('create',source,archive,ok=False)
    owner('restore',archive,restored,'--sha256',saved,ok=False)
    same(saved,digest(archive),'repeated publication overwrote archive')
    fail=d/'not-published'
    owner('restore',archive,fail,'--sha256','0'*64,ok=False)
    owner('restore',archive,fail,'--sha256',saved,'--max-bytes','4096',ok=False)
    owner('create',source,fail,'--max-bytes','4096',ok=False)
    owner('restore',archive,d/'no-parent'/'world.db','--sha256',saved,ok=False)
    Path(str(fail)+'-wal').touch()
    owner('restore',archive,fail,'--sha256',saved,ok=False)
    Path(str(fail)+'-wal').unlink()
    same(fail.exists(),False,'failure published a file')
    mutated=d/'future.zip'
    with zipfile.ZipFile(archive) as z, zipfile.ZipFile(mutated,'x') as out:
        m=json.loads(z.read('manifest.json')); m['format']='aiworld.private-save/127'
        out.writestr('manifest.json',json.dumps(m))
        with z.open('world.db') as inp,out.open('world.db','w') as target:
            shutil.copyfileobj(inp,target)
    owner('restore',mutated,fail,'--sha256',digest(mutated),ok=False)
    same(fail.exists(),False,'unknown version published')
    clone=d/'repeat.db'
    owner('restore',archive,clone,'--sha256',saved)
    for p in [restored,clone]:
        cli('run','--db',p,'--days','7','--mind','mock',env={**os.environ,'AIWORLD_STORAGE181':'1' if p==restored else '0'})
    same(rows(restored),rows(clone),'7-day continuation differs')
    before_crash=rows(restored)
    s="import os,sqlite3,sys;c=sqlite3.connect(sys.argv[1]);c.execute('BEGIN IMMEDIATE');c.execute(\"UPDATE meta SET value='0' WHERE key='now'\");os._exit(19)"
    child=subprocess.run([sys.executable,'-c',s,str(restored)],timeout=10)
    same(child.returncode,19,'crash fixture')
    same(rows(restored),before_crash,'uncommitted write survived crash')
    same(check(restored),check(clone),'reopen after crash')
    with contextlib.closing(sqlite3.connect(clone)) as c:
        c.execute('DROP INDEX events_subject');c.commit()
    lost=d/'index-lost.zip'
    rb=json.loads(owner('create',clone,lost))
    repaired=d/'repaired.db'
    owner('restore',lost,repaired,'--sha256',rb['archive_sha256'])
    same(rows(repaired),rows(clone),'index repair changed rows')
    with contextlib.closing(sqlite3.connect(repaired)) as c:
        same(c.execute("SELECT COUNT(*) FROM sqlite_schema WHERE type='index' AND name='events_subject'").fetchone()[0],1,'index not rebuilt')
    # Isolated no-op God rows test the dossier read. The whole projection uses authentic game events.
    with contextlib.closing(sqlite3.connect(clone)) as c:
        now=int(c.execute("SELECT value FROM meta WHERE key='now'").fetchone()[0])
        for id in [1]+[2]*100:
            c.execute("INSERT INTO events(t,kind,subject,payload) VALUES(?,'god',NULL,?)",(now,json.dumps({'type':'god','targets':[id],'ops':[],'note':'test181'})))
        c.commit()
        oracle=[(t,json.loads(p)) for t,k,sub,p in c.execute('SELECT t,kind,subject,payload FROM events ORDER BY seq')
                if (k=='god' and 1 in json.loads(p)['targets']) or (sub==1 and k not in ('god','reflected','payday','living_costs','consumption'))][-6:]
    old=check(clone,'--resident','1','--limit','6',env={**os.environ,'AIWORLD_STORAGE181':'0'})['history']
    new=check(clone,'--resident','1','--limit','6',env={**os.environ,'AIWORLD_STORAGE181':'1'})['history']
    same([x[0] for x in new],[x[0] for x in oracle],'dossier timestamps')
    same([x[1]['type'] for x in new],[x[1]['type'] for x in oracle],'dossier event types')
    same(new[-1][1]['note'],'test181','correct last event')
    if len(old)>=len(new):raise RuntimeError('historical negative control did not reproduce')
    return dict(seed=seed,days=a.days,residents=a.residents,events=b['replay']['events'],source_rows=raw,
                wallet=b['replay']['wallet_total'],clock=b['replay']['clock'],world_digest=b['replay']['world_digest'],
                db_bytes=b['world_bytes'],archive_bytes=b['archive_bytes'],restore_ms=restore_ms,
                history_base=len(old),history_candidate=len(new),failure_and_reopen='pass')
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--bin',type=Path,required=True); p.add_argument('--checker',type=Path,required=True)
    p.add_argument('--pack',type=Path,default=Path('data/world/kyiv-2019'))
    p.add_argument('--script',type=Path,default=Path('scripts/storage181.py'))
    p.add_argument('--seeds',type=int,nargs='+',required=True);p.add_argument('--days',type=int,default=35)
    p.add_argument('--residents',type=int,default=16)
    a=p.parse_args()
    for k in ['bin','checker','pack','script']:setattr(a,k,getattr(a,k).resolve(strict=True))
    with tempfile.TemporaryDirectory(prefix='r6-181-fictitious-') as tmp:
        for seed in a.seeds:
            print(json.dumps(campaign(a,seed,Path(tmp)/str(seed)),sort_keys=True),flush=True)
if __name__=='__main__': main()
