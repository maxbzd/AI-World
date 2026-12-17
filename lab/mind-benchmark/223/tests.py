import copy, tempfile, unittest, sqlite3, json
from pathlib import Path
from run import clone,sha,read,delta
from audit import load,validate
class Tests(unittest.TestCase):
    def setUp(self):self.data=load(Path(__file__).resolve().parent/'evidence')
    def audit(self):return validate(*self.data,list(range(223001,223009)),100,30)
    def test_valid(self):self.assertEqual(self.audit()['equal_replay_arms'],24)
    def test_duplicate(self):
        self.data[0].append(self.data[0][0])
        with self.assertRaisesRegex(ValueError,"changed planned"):self.audit()
    def test_drop_world(self):
        self.data[0].pop()
        with self.assertRaisesRegex(ValueError,"changed planned"):self.audit()
    def test_altered_source(self):
        self.data[2][0]['source_sha256_post']='x'
        with self.assertRaisesRegex(ValueError,'source changed'):self.audit()
    def test_rerun_not_replay(self):
        next(x for x in self.data[1] if x['world_id'].endswith('-resume'))['core']['calls']=1
        with self.assertRaisesRegex(ValueError,'unrecorded call'):self.audit()
    def test_wrong_clock(self):
        self.data[1][-1]['now']-=1
        with self.assertRaisesRegex(ValueError,'clock'):self.audit()
    def test_wrong_parent(self):
        self.data[0][2]['parent_id']=None
        with self.assertRaisesRegex(ValueError,'ancestry'):self.audit()
    def test_state_drift(self):
        next(x for x in self.data[1] if x['world_id'].endswith('-observe'))['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'replay event'):self.audit()
    def test_mislabeled_seed(self):
        self.data[1][0]['core']['game_seed']+=1
        with self.assertRaisesRegex(ValueError,'stream mismatch'):self.audit()
    def test_missing_intervention(self):
        next(x for x in self.data[1] if x['world_id'].endswith('-housing'))['first_divergence']=None
        with self.assertRaisesRegex(ValueError,'divergence'):self.audit()
    def test_protect_original(self):
        with tempfile.TemporaryDirectory() as t:
            f=Path(t)/'src';f.write_bytes(b'x');d=Path(t)/'dst'
            with self.assertRaisesRegex(ValueError,'fresh destination'):clone(f,f,sha(f))
            with self.assertRaisesRegex(ValueError,'source hash'):clone(f,d,'aa')
            Path(str(f)+'-wal').touch()
            with self.assertRaisesRegex(ValueError,'quiescent'):clone(f,d,sha(f))
    def test_immutable_read_refuses_wal(self):
        with tempfile.TemporaryDirectory() as t:
            f=Path(t)/'test.db'; f.touch(); Path(str(f)+'-wal').write_bytes(b'pending')
            with self.assertRaisesRegex(ValueError,'uncheckpointed'):
                with read(f):pass
    def test_only_one_exact_follow_on_right(self):
        marker={"type":"god","targets":[1],"ops":[{"op":"observe","enabled":True}],"note":""}
        def db(p,entries):
            with sqlite3.connect(p) as c:
                c.execute("create table events(seq integer,t integer,kind text,subject integer,payload text)")
                c.executemany("insert into events values(?,?,?,?,?)",[(i+1,0,"god",None,json.dumps(x)) for i,x in enumerate(entries)])
        with tempfile.TemporaryDirectory() as t:
            a=Path(t)/'empty';db(a,[])
            for i,(entries,equal) in enumerate([([marker],True),([marker,marker],False),
                ([dict(marker,targets=[2])],False),([dict(marker,ops=marker["ops"]+[{"op":"attention","weeks":2}])],False),
                ([dict(marker,ops=[{"op":"observe","enabled":1}])],False)]):
                b=Path(t)/str(i);db(b,entries)
                self.assertEqual(delta(a,b,True) is None,equal)
                self.assertIsNotNone(delta(b,a,True))
if __name__=='__main__':unittest.main()
