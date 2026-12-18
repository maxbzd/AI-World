"""Offline temporary source assembly. Require a clean detached checkout; no merge commit or branch update."""
import pathlib,subprocess,tempfile
P=pathlib.Path
BASE='5f3e190d7498f94ad6a0635a7e2181822f46b224'
PINS=('cecf59ed282840a0f1580a3e5c0981c8fc394854','bf4ae7232d5b95d4fd15c5825f887fa0f31043e6','8a3cf3e3ca707add5f9089192f3c66280a663f77')
def git(*a,check=True):return subprocess.run(['git',*a],capture_output=True,check=check)
if git('symbolic-ref','-q','HEAD',check=False).returncode==0 or git('status','--porcelain').stdout:raise SystemExit('Need a clean detached disposable checkout')
for sha in PINS:
    for row in git('diff','--name-status',BASE,sha,'--','core/src').stdout.decode().splitlines():
        tag,name=row.split('\t');p=P(name)
        if tag=='A':
            if p.exists():raise SystemExit('Duplicate: '+name)
            p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(git('show',f'{sha}:{name}').stdout)
        elif tag=='M':
            with tempfile.TemporaryDirectory() as td:
                before,donor=P(td)/'before',P(td)/'donor';before.write_bytes(git('show',f'{BASE}:{name}').stdout);donor.write_bytes(git('show',f'{sha}:{name}').stdout)
                p.write_bytes(git('merge-file','--union','-p',str(p),str(before),str(donor)).stdout)
        else:raise SystemExit('Unexpected '+row)
P('core/examples/consent167_joint.rs').write_bytes(P('lab/internet-2027/167-consent/joint.rs').read_bytes())

from joint_hooks import reconcile
reconcile()
