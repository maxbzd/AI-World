import tempfile,unittest
from run import *
class Test(unittest.TestCase):
    def test_inherited_city(self):
        self.assertEqual(resolved_city({"city":None},"kyiv"),"kyiv")
        self.assertEqual(resolved_city({"city":"berlin"},"kyiv"),"berlin")
    def test_hash_mutation(self):
        for key in ('state','sha256','events'):
            a=dict(state='s',sha256='h',events=5);b=dict(a);b[key]='other'
            with self.subTest(key=key),self.assertRaises(ValueError):check(a,b)
    def test_dup_json(self):
        with self.assertRaises(ValueError):parse('{"k":2,"k":3}')
    def test_nonfinite(self):
        with self.assertRaises(ValueError):parse('[NaN]')
    def test_dup_world(self):
        with self.assertRaises(ValueError):indexed([{'id':'a'},{'id':'a'}],'id')
    def test_missing_seed(self):
        with self.assertRaisesRegex(ValueError,'planned world'):summary([],None)
    def test_currency_precision(self):
        self.assertEqual(minor(12.35),1235)
        self.assertEqual(minor(12.349999999999998),1235)
        with self.assertRaises(ValueError):minor('0.0001')
    def test_negative_income(self):
        with self.assertRaises(ValueError):top([1,-1])
    def test_all_zero(self):self.assertIsNone(top([0,0]));self.assertIsNone(ratio(0,0))
    def test_empty(self):self.assertIsNone(top([]));self.assertIsNone(stats([])['p90'])
    def test_shares(self):self.assertEqual(top([0]*9+[23]),1);self.assertEqual(top([5]*10),.1)
    def test_composition(self):
        self.assertEqual(cohort({'a','b'},{'b','c'}),dict(retained=['b'],exits=['a'],entrants=['c']))
        self.assertEqual(cohort({1},{}),dict(retained=[],exits=[1],entrants=[]))
    def test_mask(self):
        v=counterexamples()['mean_masks'];self.assertGreater(v['mean_after'],v['mean_before']);self.assertTrue(all(x<0 for x in v['bottom_two_losses']))
    def test_levelling(self):
        v=counterexamples()['levelling_down'];self.assertLess(v['range_after'],v['range_before']);self.assertTrue(all(x<0 for x in v['individual_changes']))
    def test_external(self):
        d=dict(source='fixture',year=2019,units='minutes',city='A')
        for k in d:
            with self.subTest(k=k),self.assertRaises(ValueError):path_ref({i:v for i,v in d.items() if i!=k})
        self.assertEqual(path_ref(d),d)
    def test_wallet_excludes_deposit(self):
        self.assertEqual(wallet(dict(cash_uah=10.01,deposit_uah=5.05)),496)
    def test_wrong_pin(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);(p/'216').mkdir();(p/'216'/'groups.json').write_text('{}')
            with self.assertRaisesRegex(ValueError,'input blob'):verify_inputs(p)
if __name__=='__main__':unittest.main()

