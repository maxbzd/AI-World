import inspect,json,sqlite3,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import phased as p
class Stages(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup)
        self.r=Path(self.t.name);self.prog=self.r/'bin';self.prog.write_text('test');self.pack=self.r/'pack';self.pack.mkdir();self.out=self.r/'campaign'
    def test_missing_baseline_rejected(self):
        with self.assertRaisesRegex(ValueError,'begin'):p.phase(self.out,self.prog,self.pack,12,3,[7,7],1)
        self.assertFalse(self.out.exists())
    def test_cannot_reuse_preexisting_dir(self):
        self.out.mkdir()
        with self.assertRaises(FileNotFoundError):p.phase(self.out,self.prog,self.pack,12,3,[7,7],0)
    def test_cannot_reuse_different_world(self):
        self.out.mkdir();(self.out/'configuration.json').write_text('{}')
        with self.assertRaisesRegex(ValueError,'configuration mismatch'):p.phase(self.out,self.prog,self.pack,12,3,[7,7],0)
    def test_markers_never_replace(self):
        dst=self.r/'record';p.save(dst,{'ok':1})
        with self.assertRaises(FileExistsError):p.save(dst,{'ok':2})
        self.assertEqual(p.read(dst),{'ok':1})
    def test_same_stage_not_rerun(self):
        self.out.mkdir();cfg={'seed':12,'residents':3,'days':[7,7],'base_binary_sha256':p.e.hfile(self.prog),'pack_inputs':{}}
        p.save(self.out/'configuration.json',cfg);p.save(self.out/'phase-0.json',{'test':True})
        with self.assertRaisesRegex(ValueError,'already published'):p.phase(self.out,self.prog,self.pack,12,3,[7,7],0)
    def test_later_phase_demands_matching_earlier_proof(self):
        self.out.mkdir();cfg={'seed':12,'residents':3,'days':[7,7],'base_binary_sha256':p.e.hfile(self.prog),'pack_inputs':{}}
        p.save(self.out/'configuration.json',cfg);p.save(self.out/'phase-0.json',{'genesis':{'test':0}})
        with patch.object(p.e,'state',return_value={'test':1}),self.assertRaisesRegex(ValueError,'differs from published proof'):p.phase(self.out,self.prog,self.pack,12,3,[7,7],1)
if __name__=='__main__':unittest.main()
