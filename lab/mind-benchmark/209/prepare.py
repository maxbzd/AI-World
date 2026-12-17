"""Extract reviewed inputs from a prepopulated local Git object database, no fetch."""
import argparse, subprocess,os
from pathlib import Path
PINS={'203':'522d9169de703aadf66ebd86b2e2e42409e6036b','208':'0d68d876ae702ad0e0276fa5a38aca76d3457fb1','211':'213b0c311d43d9e4e118c4194d90b493cf4de68e'}
def materialize(repo,out):
    env={**os.environ,'GIT_NO_LAZY_FETCH':'1','GIT_TERMINAL_PROMPT':'0','GIT_ALLOW_PROTOCOL':'file'}
    items=[('203','lab/mind-free/203/pack203.py','p203.py'),* [('208','lab/mind-benchmark/208/'+f,f) for f in ('registry.json','eligibility.json')]]
    items += [('211','lab/mind-benchmark/211/'+f,'211/'+f) for f in ('bench211.py',*['schemas/'+s+'.json' for s in ('manifest','plan','dev-key','public','attempts','scores','worlds','coverage')])]
    for k,path,target in items:
        b=subprocess.check_output(['git','-C',str(repo),'show',PINS[k]+':'+path],env=env)
        p=out/target;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('repo',type=Path);ap.add_argument('out',type=Path);a=ap.parse_args();materialize(a.repo,a.out)
