import tempfile,time,unittest
from pathlib import Path
from run import *
from audit import audit
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.d=Path(self.tmp.name)
        self.obs=rows(HERE/'public.jsonl');self.p=planned(self.obs[0]);self.ref=load((HERE/'refs209.json').read_text())[0];self.w=self.d/'weights'
    def test_missing_shard(self):
        m=load((HERE/'snapshot-lock.json').read_text())['Qwen/Qwen3-4B-Instruct-2507'];ss=[f for f in m['files'] if f['rfilename'].endswith('safetensors')];self.assertEqual(len(ss),3)
        for f in ss:
            with self.assertRaisesRegex(ValueError,'missing'):verify_file(self.d/f['rfilename'],f['size'],f['lfs']['sha256'])
    def test_same_length_swapped_weights(self):
        self.w.write_bytes(b'AB')
        with self.assertRaisesRegex(ValueError,'hash mismatch'):verify_file(self.w,2,sh(b'BA'))
    def test_tokenizer_substitution(self):
        with self.assertRaisesRegex(ValueError,'tokenizer substitution'):check_tokens([99]*self.ref['tokens'],self.ref)
    def test_one_field_prompt_changed(self):
        with self.assertRaisesRegex(ValueError,'changed #209'):prompt({**self.obs[0],'observation':'изменилось'},self.ref)
    def test_broken_json(self):self.assertEqual(classify('{"intent":','eos'),('invalid','{"intent":',None))
    def test_blank_kept(self):self.assertEqual(classify('','eos'),('invalid','',None))
    def test_no_repair(self):
        s='{"intent":"i","first_step":"a","rationale":"x","abstain":false}'
        self.assertEqual(classify(s,'eos')[0],'ok');self.assertEqual(classify(s,'limit')[0],'invalid')
        self.assertEqual(classify(s[:-1]+',"abstain":true}','eos')[0],'invalid')
    def test_hide_reasoning(self):self.assertEqual(classify('<think>x','eos'),('invalid',None,None))
    def test_real_timeout(self):
        with self.assertRaisesRegex(TimeoutError,'wall deadline'):
            with deadline(.03):time.sleep(.5)
    def receipt(self):
        cid=self.p['case_id'];wr(self.d/(cid+'.intent'),{'case_id':cid,'run_id':RUN_ID,'plan_sha256':sh(canonical(self.p).encode())})
        x={'attempt':record(self.p,'invalid','Hello',None,1.0),'trace':{'case_id':cid,'stop':'eos'}}
        return self.d/(cid+'.done'),x
    def test_ambiguous_intent_no_repeat(self):
        self.receipt()
        with self.assertRaisesRegex(ValueError,'ambiguous'):pending(self.d,[self.p])
    def test_idempotent_recovery(self):
        f,x=self.receipt();wr(f,x);self.assertEqual(pending(self.d,[self.p]),[])
        finalize(self.d,[self.p]);finalize(self.d,[self.p]);self.assertEqual(len(rows(self.d/'attempts.jsonl')),1)
    def test_corrupt_completed_receipt_before_another_dispatch(self):
        f,x=self.receipt();x['attempt']['status']='ok';wr(f,x)
        with self.assertRaisesRegex(ValueError,'classification mismatch'):pending(self.d,[self.p,planned(self.obs[1])])
    def test_duplicate_intent_cannot_replace(self):
        f,x=self.receipt();wr(f,x)
        with self.assertRaises(FileExistsError):wr(f,{'x':'new'})
    def test_unchanged_capture(self):self.assertEqual(audit(HERE)['real_primary_texts'],12)
if __name__=='__main__':unittest.main(verbosity=2)
