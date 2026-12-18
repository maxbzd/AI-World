"""Stage ONLY on a clean detached disposable worktree; never merges or updates a remote."""
import pathlib,subprocess,sys,tempfile
if sys.argv[1:]!=['--disposable']:sys.exit('Use only in a new, detached worktree: --disposable')
def git(*a,ok=True):
    p=subprocess.run(['git',*a],capture_output=True)
    if ok and p.returncode:raise RuntimeError(p.stderr.decode())
    return p
if git('symbolic-ref','-q','HEAD',ok=False).returncode==0 or git('status','--porcelain').stdout:sys.exit('Not detached and clean')
base='5f3e190d7498f94ad6a0635a7e2181822f46b224'
p96='cecf59ed282840a0f1580a3e5c0981c8fc394854'
p148='cd23bcaf005d18948f0334483646df6242bb8901'
for pin in [p96,p148]:
 for line in git('diff','--name-status',base,pin,'--','core/src').stdout.decode().splitlines():
    status,rel=line.split('\t');target=pathlib.Path(rel)
    if status=='A':
        if target.exists():sys.exit('Path already exists: '+rel)
        target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(git('show',f'{pin}:{rel}').stdout)
    elif status=='M':
        original=git('show',f'{base}:{rel}').stdout;other=git('show',f'{pin}:{rel}').stdout
        with tempfile.TemporaryDirectory() as td:
            a,b=pathlib.Path(td)/'base',pathlib.Path(td)/'incoming'
            a.write_bytes(original);b.write_bytes(other)
            proc=git('merge-file','--union','-p',str(target),str(a),str(b),ok=False)
            if proc.returncode!=0:raise RuntimeError(proc.stderr.decode())
            target.write_bytes(proc.stdout)
    else:sys.exit('Unexpected change: '+line)
pathlib.Path('core/examples/joint153.rs').write_bytes(pathlib.Path('lab/internet-2027/153-services/joint.rs').read_bytes())
