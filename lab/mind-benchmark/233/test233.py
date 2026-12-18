import copy,json,sys,tempfile,unittest
from pathlib import Path
from assemble import sha1blob,verify
from candidate import atlas,lines,pair
class Tests(unittest.TestCase):
    def test_tamper(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);(p/'f').write_bytes(b'forged')
            with self.assertRaisesRegex(ValueError,'blob mismatch'):verify(p,{'f':sha1blob(b'original')})
            (p/'f').write_bytes(b'original');verify(p,{'f':sha1blob(b'original')})
    def test_symlink(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);(p/'x').symlink_to(p/'missing')
            with self.assertRaisesRegex(ValueError,'symlink'):verify(p,{})
    def test_fifo(self):
        import os
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);os.mkfifo(p/'orphan')
            with self.assertRaisesRegex(ValueError,'special file'):verify(p,{})
    def test_missing(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaisesRegex(ValueError,'missing'):verify(Path(t),{'x':'f'*40})
    def test_extra(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t)/'x').touch()
            with self.assertRaisesRegex(ValueError,'unexpected'):verify(Path(t),{})
    def test_atlas_missing(self):
        with self.assertRaisesRegex(ValueError,'atlas'):atlas((ROOT/'brief/ATLAS.md').read_text().replace('| 30.4 |','| 30.3 |'))
    def test_annual_wrong_section(self):
        import re
        s=(ROOT/'brief/ATLAS.md').read_text()
        with self.assertRaisesRegex(ValueError,'annual'):atlas(re.sub(r'(92\.md\) \| )\d\d',r'\g<1>31',s,count=1))
    def test_story_missing(self):
        with self.assertRaisesRegex(ValueError,'story'):atlas((ROOT/'brief/ATLAS.md').read_text().replace('ОПЫТ 08','ОПЫТ 07'))
    def test_attempt_missing(self):
        with self.assertRaisesRegex(ValueError,'missing'):pair(PLAN,ACT[:-1])
    def test_duplicate(self):
        with self.assertRaisesRegex(ValueError,'duplicate'):pair(PLAN,ACT[:-1]+ACT[:1])
    def test_fake_weight_success(self):
        a=copy.deepcopy(ACT);a[0].update(status='ok',output={'fixture':True})
        with self.assertRaisesRegex(ValueError,'full-model'):pair(PLAN,a)
    def test_revision(self):
        a=copy.deepcopy(ACT);a[0]['model_revision']='different'
        with self.assertRaisesRegex(ValueError,'origin'):pair(PLAN,a)
    def test_cost(self):
        a=copy.deepcopy(ACT);a[0]['cost']['minor']=1
        with self.assertRaisesRegex(ValueError,'spend'):pair(PLAN,a)
    def test_empty_rule(self):
        a=copy.deepcopy(ACT);next(x for x in a if x['status']=='ok')['output']={}
        with self.assertRaisesRegex(ValueError,'empty success'):pair(PLAN,a)
if __name__=='__main__':
    ROOT=Path(sys.argv.pop(1));PLAN=lines(ROOT/'209/evidence/plan.jsonl');ACT=lines(ROOT/'209/evidence/attempts.jsonl');unittest.main()
