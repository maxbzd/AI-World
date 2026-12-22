"""Materialize a temporary #124 + #127 *core-only test build*, not a release."""
import json,os,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
def build(repo,dst):
    repo=Path(repo).resolve();dst=Path(dst).resolve()
    def git(*a,codes=(0,),cwd=repo):
        p=subprocess.run(['git','-C',str(cwd),*a],text=True,capture_output=True)
        if p.returncode not in codes:raise ValueError(p.stderr)
        return p.stdout.strip()
    m=json.loads((HERE/'manifest.json').read_text());pins={i['n']:i['sha'] for i in m['dependencies']}
    tree,*conf=git('merge-tree','--merge-base='+m['base'],'--name-only','--no-messages',pins[124],pins[127],codes=(1,)).splitlines()
    expected={'core/src/events.rs','core/src/world.rs','core/src/sim.rs','core/src/replay.rs','server/src/events_db.rs'}
    if set(conf)!=expected or dst.exists():raise ValueError('unexpected conflicts or used directory')
    tip=git('-c','user.name=temporary bench','-c','user.email=test@invalid.test','commit-tree',tree,'-p',pins[124],'-p',pins[127],'-m','unpublished #131 pair')
    git('worktree','add','--detach',str(dst),tip)
    for name in sorted(expected):
        if name.startswith('server/'):continue  # no HTTP build here; leave conflict explicit
        f=dst/name;s=f.read_text();out=[]
        for line in s.splitlines(keepends=True):
            if line.startswith(('<<<<<<< ','>>>>>>> ')):continue
            if line.rstrip()=='=======':
                if name=='core/src/sim.rs':out.append('            }\n')
                continue
            out.append(line)
        f.write_text(''.join(out))
    print(json.dumps({'tree':tree,'core_diff':git('diff','--stat','--','core',cwd=dst),'server':'not resolved or built'}))
if __name__=='__main__':build(*sys.argv[1:])
