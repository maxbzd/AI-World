"""Run offline against the three staged archives: python3 -B tests.py ARCHIVE_DIR."""
import hashlib,json,sys,tempfile,unittest,zipfile
from pathlib import Path
import pack
A=Path(sys.argv.pop(1)).resolve()
class Checks(unittest.TestCase):
    def setUp(self):self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.d=Path(self.temp.name)
    def mutate(self,fn):
        with zipfile.ZipFile(A/'selection.zip') as z, zipfile.ZipFile(self.d/'x','x') as out:
            for i in z.infolist():
                replace=fn(i,z.read(i))
                if replace is not None:out.writestr(i,replace)
    def rejected(self,path,stage='selection'):
        with self.assertRaises((ValueError,zipfile.BadZipFile)):pack.unpack(stage,path,self.d/'u')
    def test_corrupt_archive(self):
        x=self.d/'x';x.write_bytes((A/'selection.zip').read_bytes()[:-22]);self.rejected(x)
    def test_stage_swap(self):self.rejected(A/'training.zip')
    def test_rehashed_tamper_rejected_by_independent_manifest(self):
        with zipfile.ZipFile(A/'selection.zip') as z:altered=b'#'+z.read('src/run.py')[1:]
        def change(i,d):
            if i.filename=='src/run.py':return altered
            if i.filename=='stage.json':
                o=json.loads(d);p=o['files']['src/run.py'];p['sha256']=hashlib.sha256(altered).hexdigest();return json.dumps(o,indent=2,sort_keys=True).encode()+b'\n'
            return d
        self.mutate(change);self.rejected(self.d/'x')
    def test_exact_member_set(self):
        self.mutate(lambda i,d:None if i.filename=='inputs/p203.py' else d);self.rejected(self.d/'x')
    def test_stage_deadline(self):
        with self.assertRaisesRegex(TimeoutError,'deadline'):
            pack.timed([sys.executable,'-c','import time;time.sleep(15)'],self.d,.05,{},self.d/'log')
    def test_no_cross_stage_exam(self):
        for s in ('training','selection'):
            m,_=pack.manifest(s);self.assertFalse(any('dev-key' in f or 'scores' in f or 'test.jsonl' in f for f in m['files']))
    def test_positive(self):
        for s in ('selection','training','evaluation'):pack.unpack(s,A/(s+'.zip'),self.d/s)
if __name__=='__main__':unittest.main()
