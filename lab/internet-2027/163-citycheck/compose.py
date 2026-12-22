#!/usr/bin/env python3
"""Temporary ordered trial: site-only refs -> Git three-way tree, never resolve or push conflicts."""
import argparse,json,os,pathlib,re,subprocess
BASE="5f3e190d7498f94ad6a0635a7e2181822f46b224"
PINS=[[155,237,"83dcff935806278c35b92125cf9c29a1db864ee5"],[156,127,"ce126ced21b5078d9d2d308b770fe0b6c0a9305c"],[157,135,"a7e254388941aff8f4b6c1f486496433b7ba0835"],[158,136,"c4178678fbe9a959626b805a1914045a1355f501"],[159,138,"bb4bf210c5d51bad4cee2035d66b6b4d2afa9d7b"],[160,232,"b98a9ab481ab2909b3a2b714e5a55bd44a830990"],[161,221,"4ecdd86081003ab9cd11f10802e8d0756b446cc5"],[162,233,"f72c9f60862c6aebe2cc4685889d72bacf936ae3"]]
def git(*args,check=True,env=None):
    r=subprocess.run(["git",*args],text=True,capture_output=True,env=env)
    if check and r.returncode: raise RuntimeError(r.stderr or r.stdout)
    return r
def main():
    p=argparse.ArgumentParser();p.add_argument("--out",type=pathlib.Path);p.add_argument("--fetch",action="store_true");a=p.parse_args()
    if a.fetch:git("fetch","--depth=1","--filter=blob:none","origin",*[f"+refs/pull/{pr}/head:refs/verify163/n{n}" for n,pr,_ in PINS])
    env=dict(os.environ,GIT_AUTHOR_NAME="Citycheck",GIT_AUTHOR_EMAIL="local@invalid",GIT_COMMITTER_NAME="Citycheck",GIT_COMMITTER_EMAIL="local@invalid",GIT_AUTHOR_DATE="2026-12-01T00:00:00Z",GIT_COMMITTER_DATE="2026-12-01T00:00:00Z")
    cur=BASE; rows=[]; paths={}
    for n,pr,sha in PINS:
        actual=git("rev-parse",f"refs/verify163/n{n}").stdout.strip()
        if actual!=sha: raise ValueError(f"pin drift for {n}: expected {sha}, got {actual}; review before repinning")
        paths[n]=set(git("diff","--name-only",BASE,sha).stdout.splitlines())
        if cur is None:
            rows.append({"n":n,"status":"not_applied_after_conflict"});continue
        m=git("merge-tree","--write-tree","--name-only","--no-messages",f"--merge-base={BASE}",cur,sha,check=False)
        if m.returncode not in (0,1):raise RuntimeError(m.stderr)
        tree,*names=m.stdout.strip().splitlines()
        if m.returncode:
            rows.append({"n":n,"status":"conflict","paths":names});cur=None;continue
        cur=git("commit-tree",tree,"-p",cur,"-m",f"Temporary test: add {n} {sha}",env=env).stdout.strip()
        rows.append({"n":n,"status":"temporary_tree","tree":tree})
    result={"base":BASE,"pins":[{"n":n,"pr":pr,"sha":sha} for n,pr,sha in PINS],"order":rows,"complete":cur is not None,"temporary_commit":cur,"shared_paths":{str(n)+"/"+str(m):sorted(paths[n]&paths[m]) for n in paths for m in paths if m>n and paths[n]&paths[m]}}
    out=json.dumps(result,indent=2,sort_keys=True)+"\n"
    if a.out:a.out.write_text(out)
    else:print(out,end="")
    return 0 if cur else 2
if __name__=="__main__":raise SystemExit(main())

