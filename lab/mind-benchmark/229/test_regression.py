import copy, unittest
from audit229 import Reject,audit,canon,sha,strict
from controls229 import base, encoded,example
class Extra(unittest.TestCase):
    def test_semantic_substitution_same_shape_and_summary(self):
        t,e=base();e['rows'][0]['output']['intent']='A different wish'
        with self.assertRaisesRegex(Reject,'^TERMINAL_RECEIPT$'): audit(*encoded(t,e))
    def test_timeout_relabelled_with_plausible_answer(self):
        t,e=base();x=e['rows'][2];x.update(status='ok',output=copy.deepcopy(e['rows'][0]['output']))
        e['summary']={'ok':3,'abstained':1}
        with self.assertRaisesRegex(Reject,'^TERMINAL_RECEIPT$'): audit(*encoded(t,e))
    def test_noncanonical_boolean_count(self):
        t,e=base();e['summary']['timeout']=True
        with self.assertRaisesRegex(Reject,'^FALSE_SUMMARY$'): audit(*encoded(t,e))
    def test_float_overflow(self):
        with self.assertRaisesRegex(Reject,'^JSON$'): strict(b'{"x":1e9999}')
    def test_world_fact_from_other_arm(self):
        t,e=base();e['rows'][0]['fact_refs']=[e['rows'][2]['fact_refs'][0]]
        with self.assertRaisesRegex(Reject,'^WORLD$'): audit(*encoded(t,e))
    def test_order_invariant(self):
        self.assertEqual(audit(*example('honest_mixed_outcomes')),audit(*example('shuffled_rows_same_result')))
    def test_long_text_refused_before_matching(self):
        t,e=base();e['families'][0]['text']='a '*1001
        with self.assertRaisesRegex(Reject,'^SIZE$'): audit(*encoded(t,e))
    def test_parser_limits(self):
        with self.assertRaisesRegex(Reject,'^SIZE$'):strict(b' '*(2**20+1))
    def test_can_never_grant_cloud_access(self):
        for n in ['valid_bilingual_abstention','honest_mixed_outcomes']:
            self.assertFalse(audit(*example(n))['launch_authorization'])
if __name__=='__main__': unittest.main()
