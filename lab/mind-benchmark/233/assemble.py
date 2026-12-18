"""Materialize pinned Git blobs without checkout, merge, hooks or executing input files."""
import argparse, hashlib, json, os, re, subprocess, sys
from pathlib import Path
HOME=Path(__file__).resolve().parent
BASE='ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3'
URL='https://github.com/maxbzd/AI-World.git'
def need(ok,msg):
    if not ok: raise ValueError(msg)
def lock():
    d=json.loads((HOME/'manifest.lock').read_text()); rows=d['inputs']
    need(d['repository']=='maxbzd/AI-World' and d['base']==BASE and len(rows)==25,'lock header')
    for i,row in enumerate(rows,208):
        need(row['task']==i and row['root']==f'lab/mind-benchmark/{i}' and re.fullmatch('[0-9a-f]{40}',row['sha']),'bad lock input')
    need(len({r['sha'] for r in rows})==len(rows) and len({r['pr'] for r in rows})==len(rows),'duplicate source')
    return rows
def git(repo,*args,stdin=None):
    return subprocess.run(['git','-C',str(repo),*args],input=stdin,stdout=subprocess.PIPE,check=True).stdout
def inventory(repo,rows):
    paths=[(r['sha'],r['root'],str(r['task'])) for r in rows]+[(BASE,'docs/mind-benchmark','brief')]
    files={}
    for sha,sub,dest in paths:
        tree=git(repo,'ls-tree','-rz',sha+':'+sub);need(bool(tree),'empty subtree')
        for line in tree.rstrip(b'\0').split(b'\0'):
            tag,raw=line.split(b'\t',1); mode,kind,oid=tag.decode().split()
            path=raw.decode(); rel=Path(path)
            need(mode in ['100644','100755'] and kind=='blob' and not rel.is_absolute() and '..' not in rel.parts,'invalid input node')
            files[dest+'/'+path]=oid
    return files
def sha1blob(b):return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
def verify(out,files):
    need(out.is_dir() and not out.is_symlink(),'missing root')
    actual=set()
    for p in out.rglob('*'):
        need(not p.is_symlink(),'symlink in materialization')
        if p.is_file():actual.add(p.relative_to(out).as_posix())
        else:need(p.is_dir(),'unexpected special file')
    need(actual==set(files),'missing/unexpected file')
    for name,oid in files.items():need(sha1blob((out/name).read_bytes())==oid,'blob mismatch: '+name)
def run(repo,out,fetch=False,check=False):
    rows=lock()
    if fetch:
        repo.mkdir(parents=True,exist_ok=True)
        if not (repo/'.git').exists():git(repo,'init','-q')
        git(repo,'fetch','-q','--no-tags','--depth=1','--filter=blob:none',URL,BASE,*[r['sha'] for r in rows])
    files=inventory(repo,rows)
    if fetch:git(repo,'fetch','-q','--no-tags','--no-write-fetch-head','--stdin',URL,stdin=('\n'.join(sorted(set(files.values())))+'\n').encode())
    if not check:
        out.mkdir(parents=True,exist_ok=True);need(not out.is_symlink() and not any(out.iterdir()),'destination must be empty')
        for name,oid in files.items():
            b=git(repo,'cat-file','blob',oid);need(sha1blob(b)==oid,'Git blob mismatch')
            p=out/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
    verify(out,files)
    print(f'OK 25 pinned sources; {len(files)} regular files including brief; {len(set(files.values()))} distinct blobs')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('repo',type=Path);p.add_argument('out',type=Path);p.add_argument('--fetch',action='store_true');p.add_argument('--check',action='store_true');a=p.parse_args()
    try:run(a.repo,a.out,a.fetch,a.check)
    except (ValueError,OSError,subprocess.CalledProcessError) as e:sys.exit('REJECT '+str(e))

