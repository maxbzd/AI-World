import copy,json,unittest
from pathlib import Path
from audit import assemble,envelope

class NegativeControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d=Path(__file__).with_name("evidence")
        cls.a=json.loads((d/"179001A.json").read_text());cls.b=json.loads((d/"179001B.json").read_text());cls.c=json.loads((d/"179001C.json").read_text())
    def mutate(self,fn):
        a=copy.deepcopy(self.a);fn(a)
        with self.assertRaises((ValueError,KeyError)):envelope(a)
    def test_real_control(self):
        x=assemble([self.a,self.b,self.c]);self.assertFalse(x["november_accepted"]);self.assertEqual((0,0),(x["measured_years"],x["qualified_years"]));self.assertTrue(self.a["native_replay"]);self.assertFalse(self.a["strict_gate"]["passed"])
    def test_hash(self):self.mutate(lambda a:a.update(game_sha256="0"*64))
    def test_false_green(self):self.mutate(lambda a:a.update(strict_gate=dict(passed=True)))
    def test_missing_clock_boundary(self):self.mutate(lambda a:a["earliest_disorder"][1].update(seq=3))
    def test_absent_disorder(self):self.mutate(lambda a:a.update(earliest_disorder=[]))
    def test_bad_time(self):self.mutate(lambda a:a.update(minutes=10081))
    def test_imagined_accounts(self):self.mutate(lambda a:a.update(accountless=0))
    def test_wrong_catalog(self):self.mutate(lambda a:a.update(arm="C"))
    def test_missing_birth(self):self.mutate(lambda a:a["event_counts"].update(born=0))
    def test_no_replay(self):self.mutate(lambda a:a.update(native_replay=False))
    def test_swapped_header(self):
        b=copy.deepcopy(self.b);b["initial"]="1"*64
        with self.assertRaisesRegex(ValueError,"unmatched"):assemble([self.a,b])
    def test_repeated_world(self):
        with self.assertRaisesRegex(ValueError,"duplicate"):assemble([self.a,self.a])
    def test_empty_study(self):
        with self.assertRaisesRegex(ValueError,"no evidence"):assemble([])
    def test_off_founder(self):self.mutate(lambda a:a["observed"].update(starts=1))
    def test_fake_release(self):self.mutate(lambda a:a.update(story=dict(type="linked_ready",seq=20,actor=1,origin_seq=22,work_seq=21)))
    def test_incomplete(self):
        x=assemble([self.a]);self.assertEqual(x["measured_years"],0);self.assertEqual(len(x["missing_or_partial"]),12)
if __name__=="__main__":unittest.main()
