import json,random,unittest
from pathlib import Path
from blind import pack
class Blind(unittest.TestCase):
    def setUp(self):
        self.c=json.loads(Path(__file__).with_name('prereg.json').read_bytes())
        self.rows=[dict(case_id=f"{f['family']}-{i}",method=m,status='not_run',output=None,latency_ms=None,model_revision='fixture',seed=1) for f in self.c['pairs'] for i in range(2) for m in ('base','adapter','rules')]
    def test_orphans(self):
        for rows in (self.rows[:-1],self.rows+self.rows[:1]):
            with self.assertRaises(ValueError):pack(self.c,rows,random.Random(41))
    def test_false_success(self):
        self.rows[0]['status']='ok'
        with self.assertRaises(ValueError):pack(self.c,self.rows,random.Random(42))
    def test_masks(self):
        self.rows[0].update(status='ok',output={'intent':'a','first_step':'b','rationale':'c','abstain':False})
        view,key=pack(self.c,self.rows,random.Random(43));self.assertEqual(len(view),24);self.assertEqual(len(key),24)
        self.assertEqual(sum(not r['missing_or_failed'] for r in view),1)
        self.assertTrue(all(set(r)=={'label','situation','criteria','output','missing_or_failed'} for r in view))
        self.assertNotEqual([key[r['label']]['method'] for r in view],[r['method'] for r in self.rows])
