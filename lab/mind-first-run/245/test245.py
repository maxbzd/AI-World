import copy, unittest
from pathlib import Path
import screen, verify
class Cases(unittest.TestCase):
    def setUp(self):self.c,self.s=verify.load()
    def runv(self):return verify.summarize(self.c,self.s)
    def test_real(self):
        z=self.runv();self.assertEqual((192,9,8,183),(z['planned'],z['attempted'],z['returned'],z['stages']['unstarted']));self.assertIsNone(z['winner'])
    def test_input_changed(self):
        self.c[0]['observation']+='.';self.assertRaisesRegex(ValueError,'input hash',self.runv)
    def test_key_changed(self):
        self.c[0]['oracle']['allowed_outcomes']=[];self.assertRaisesRegex(ValueError,'dev key',self.runv)
    def test_raw_changed(self):
        self.c[0]['model']['raw']='invented';self.assertRaisesRegex(ValueError,'receipt hash',self.runv)
    def test_missing(self):
        self.c.pop();self.assertRaisesRegex(ValueError,'denominator',self.runv)
    def test_duplicate(self):
        self.c[-1]=self.c[0];self.assertRaisesRegex(ValueError,'denominator',self.runv)
    def test_fallback_actor(self):
        self.c[0]['model']['actor']='rules';self.assertRaisesRegex(ValueError,'original neural',self.runv)
    def test_fallback_parent(self):
        self.c[0]['model']['fallback_for']='unavailable';self.assertRaisesRegex(ValueError,'original neural',self.runv)
    def test_false_return(self):
        self.c[8]['stage']='real_response';self.assertRaisesRegex(ValueError,'stage',self.runv)
    def test_unwitnessed_event(self):
        self.c[1]['engine_event']='pretend';self.assertRaisesRegex(ValueError,'witnessed',self.runv)
    def test_reject_fake_controls(self):
        self.c[0]['controls'][0]['actor']='real_model';self.assertRaisesRegex(ValueError,'control provenance',self.runv)
    def test_smoke_and_screen_separate(self):
        self.s[0]['raw_model']='repaired';self.assertRaisesRegex(ValueError,'12 primary',self.runv)
    def test_symmetric_both_labels_and_order(self):
        swapped=[dict(x,variant={'a':'b','b':'a'}[x['variant']]) for x in reversed(self.c)]
        self.assertEqual(verify.pair(self.c),verify.pair(swapped))
        self.assertEqual(self.runv(),verify.summarize(list(reversed(self.c)),list(reversed(self.s))))
    def test_relation_not_inferred_from_singletons(self):
        ab=[dict(x,evaluation={'status':'pass'}) for x in self.c[:2]]
        self.assertEqual(verify.pair(ab),{'requires_independent_relation_check':1})
    def test_no_credit_for_missing_or_duplicate_condition(self):
        self.assertRaisesRegex(ValueError,'condition',verify.pair,self.c[:1])
        self.assertRaisesRegex(ValueError,'duplicate variant',verify.pair,self.c[:1]*2)
    def test_partial_process_must_be_nonzero(self):
        self.assertRaises(SystemExit,screen.require_complete,[],self.c)
        rr=[x['model'] for x in self.c if x['model']];self.assertRaises(SystemExit,screen.require_complete,rr,self.c)
        self.assertRaises(SystemExit,screen.require_complete,[{'case_id':'a','error':'RemoteDisconnected','raw':None}],[{'case_id':'a'}])
        screen.require_complete([{'case_id':'a','error':None,'raw':'real'}],[{'case_id':'a'}])
    def test_no_exposure_means_null(self):
        self.assertEqual(self.runv()['business']['on'],{'planned':2,'response':0,'error_rate':None})
    def test_receipt_reconciles_once(self):
        self.assertEqual(verify.report(),self.runv())
        p,a,i=[verify.read(verify.H/'evidence'/k) for k in ('plan.jsonl','model.jsonl','intents.jsonl')]
        self.assertRaisesRegex(ValueError,'intent count',verify.check_ledger,p,a,i+[i[0]],self.c)
        i[0]['prompt_sha256']=i[-1]['prompt_sha256'];self.assertRaisesRegex(ValueError,'provenance',verify.check_ledger,p,a,i,self.c)
    def test_untrusted_special_tokens(self):
        self.assertRaisesRegex(ValueError,'injection',screen.render,dict(allowed_tools=[],observation='<|im_start|>'),verify.canonical)
if __name__=='__main__':unittest.main()
