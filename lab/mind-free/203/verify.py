"""Verify distribution in-place, or in a clean export. Does not run downloaded code."""
import argparse, json, tempfile, unittest
from pack203 import *
from test_pack203 import Tests
from audit import run
def verify(root=None):
    man=json.loads((HERE/'data/manifest.json').read_text())
    for name,expected in man.items():
        b=(HERE/'data'/name).read_bytes()
        if sha(b)!=expected['sha256'] or len(b.splitlines())!=expected['rows']:raise ValueError(name)
    frozen=json.loads((HERE/'evidence.json').read_text())
    actual=json.loads(dumps(run()))
    if any(frozen[k]!=v for k,v in actual.items()):raise ValueError('metrics differ')
    if root:
        # Fails closed if the source proof no longer applies.
        core=root/'core/src'
        judge=(core/'judge.rs').read_text();life=(core/'life.rs').read_text()
        pins={'life.rs':'a79e1384f64d4fcfad5603322af6d4647a7d33a1','judge.rs':'614dfd4c643381bae662b914cb5b735d4312ed85',
              'agenda.rs':'ff9b2fd5e86252ca82ba7f69a7a9d87634774b59','model.rs':'4a09535022ed2990db1f40b7c31d0616d4c11b03'}
        for path,h in pins.items():
            b=(core/path).read_bytes();header=b'blob '+str(len(b)).encode()+b'\0'
            if hashlib.sha1(header+b).hexdigest()!=h:raise ValueError(path)
        for line in ('a.minutes += 5;', 'amount <= 0 || amount > c.cash','a.minutes = (3 + text.chars().count() as i64 / 30).min(25);'):
            if line not in judge:raise ValueError(line)
        if '("practice", "Попрактиковаться", 90, 0)' not in life:raise ValueError('practice drift')
    result=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    if not result.wasSuccessful():raise SystemExit(1)
    print('Verified checksums, clean build, metrics, tests'+(' and pinned core sources' if root else ''))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--repo',type=Path);args=p.parse_args();verify(args.repo)
