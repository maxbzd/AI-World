"""Read all exact PR refs; perform reproducible, unpushed source trials on Git >=2.51."""
import argparse, itertools, json, os, subprocess, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
def main(repo, checkout=None):
    def git(*args, rc=(0,), data=None):
        env = {**os.environ, 'GIT_AUTHOR_NAME':'net131-local','GIT_COMMITTER_NAME':'net131-local',
               'GIT_AUTHOR_EMAIL':'lab@invalid.test','GIT_COMMITTER_EMAIL':'lab@invalid.test',
               'GIT_AUTHOR_DATE':'2027-05-01T00:00:00Z','GIT_COMMITTER_DATE':'2027-05-01T00:00:00Z'}
        p = subprocess.run(['git','-C',str(repo),*args],input=data,capture_output=True,text=True,env=env)
        if p.returncode not in rc: raise ValueError(p.stderr)
        return p.returncode,p.stdout.rstrip('\n')
    manifest=json.loads((HERE/'manifest.json').read_text()); base=manifest['base']
    heads={d['n']:d['sha'] for d in manifest['dependencies']}
    for sha in heads.values():
        git('merge-base','--is-ancestor',base,sha)
    def merge(a,b):
        rc,out=git('merge-tree','--merge-base='+base,'--write-tree','--name-only','--no-messages',a,b,rc=(0,1))
        tree,*conflicts=out.splitlines()
        if bool(rc)!=bool(conflicts): raise ValueError('unexpected merge-tree format')
        return tree,conflicts
    pairs=[]
    for a,b in itertools.combinations(heads,2):
        _,failed=merge(heads[a],heads[b]); pairs.append(dict(a=a,b=b,conflicts=failed))
    steps=[]; tip=base; unresolved=set()
    for n,sha in heads.items():
        tree,failed=merge(tip,sha)
        _,tip=git('commit-tree',tree,'-p',tip,'-p',sha,'-m',f'net131 disposable stage {n}')
        unresolved.update(failed)
        steps.append(dict(n=n,tree=tree,conflicts=failed))
    if checkout:
        if Path(checkout).exists(): raise ValueError('new checkout required')
        git('worktree','add','--detach',str(checkout),tip)
    return dict(base=base,heads=heads,pairs=pairs,conflicting_pairs=sum(bool(p['conflicts']) for p in pairs),
                steps=steps,unresolved=sorted(unresolved),temporary_tip=tip,
                disposition='blocked' if unresolved else 'needs build and runtime checks')
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('repo',type=Path);a.add_argument('--checkout',type=Path)
    args=a.parse_args();print(json.dumps(main(args.repo,args.checkout),ensure_ascii=False,indent=2))
