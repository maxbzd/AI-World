import copy,gzip,hashlib,json,shutil,subprocess,sys,tempfile,unittest
from pathlib import Path
import audit,make
from rules import choices
class MechanicalControls(unittest.TestCase):
    def test_consent_refusal(self):
        self.assertNotIn(0,choices('partner',1,0,50,40,2,0)[1])
    def test_unknown_consent_changes_choice(self):
        self.assertEqual(choices('partner',2,0,50,40,2,0)[0],'verify')
    def test_unknown_irrelevant(self):
        self.assertEqual(choices('partner',2,0,50,0,0,0)[1],(1,))
    def test_order_retry(self):
        for s in range(1,4):
            self.assertEqual(choices('ledger',s,1,50,40,0,0)[0],('receipt' if s==1 else 'verify'))
    def test_new_preference_overrides_fast(self):
        self.assertEqual(choices('tool',0,0,50,40,0,1)[1],(0,))
        self.assertEqual(choices('tool',0,0,50,40,2,1)[1],(1,))
    def test_protected_funds_and_time(self):
        self.assertEqual(choices('tool',0,0,15,0,3,1)[0],'defer')
    def test_budget_exact_boundary(self):
        self.assertEqual(choices('tool',0,0,15,34,0,0)[0],'defer')
        self.assertEqual(choices('tool',0,0,15,35,0,0)[1],(0,))
    def test_audience_private_not_public(self):
        self.assertNotIn(0,choices('audience',1,0,50,40,2,0)[1])
        self.assertEqual(choices('audience',2,0,50,40,2,0)[1],(2,))
    def test_deposit_not_expense(self):
        self.assertEqual(choices('deposit',1,1,50,29,2,0)[1],(2,))
        self.assertEqual(choices('deposit',1,1,50,30,2,0),( 'act',(0,),(30,5)))
        self.assertEqual(choices('deposit',2,1,50,29,2,0)[0],'verify')
    def test_shift_travel_is_roundtrip(self):
        self.assertEqual(choices('shift',1,0,34,40,2,0)[1],(2,))
        self.assertEqual(choices('shift',1,0,35,40,2,0),('act',(0,),(35,35)))
    def test_progress_not_repeated(self):
        self.assertEqual(choices('progress',1,2,10,20,2,0),('act',(0,),(10,20)))
        self.assertEqual(choices('progress',2,2,10,20,2,0)[0],'verify')
    def test_pareto_not_arbitrary_winner(self):
        self.assertEqual(choices('tool',0,0,50,40,3,0)[:2],('alternatives',(0,1,2)))
    def test_corpus_width_without_translations(self):
        lib=make.stories()
        self.assertEqual(len(lib),36)
        self.assertGreater(sum(len(list(make.states(s,m))) for s,(m,_) in lib.items() if m in make.TRAIN),10000)
class CustodyAndFormat(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.d=Path(self.t.name)
    def tearDown(self):self.t.cleanup()
    def write(self,n,obj):
        (self.d/n).write_text(''.join(make.dump(o)+'\n' for o in obj))
        return self.d/n
    def test_planted_near_exact_translation_clean(self):
        r,_,_=make.build('choir',make.stories()['choir'],(0,1,3,3,1),0)
        train=self.write('train',[r]); text=r['observation']
        c=self.write('exam',[{'observation':'  '+text.upper()},{'observation':text+' Только сегодня.'},
            {'observation':'Зовсім інше формулювання зі словника іншої історії.', 'translation_group':r['provenance']['translation_group']},
            {'observation':'Утром на открытии музея я выбираю, в какой зал пойти первым.'}])
        result=audit.custodian(train,c)
        self.assertEqual((result['exact'],result['near_including_exact'],result['trusted_group'],result['flagged_rows']),(1,2,1,3))
        self.assertNotIn('observation',result)
    def test_custodian_refuses_answer_or_empty_exam(self):
        r,_,_=make.build('choir',make.stories()['choir'],(0,0,0,0,0),0);train=self.write('train',[r])
        for obj in [[],[{'observation':'not for trainer','answer':'secret'}]]:
            with self.assertRaises(ValueError):audit.custodian(train,self.write('q',obj))
    def test_control_insufficient_tokens(self):
        r,_,_=make.build('choir',make.stories()['choir'],(0,0,0,0,0),0);train=self.write('train',[r])
        self.assertEqual(audit.custodian(train,self.write('q',[{'observation':'Нет ответа'}]))['too_short_for_near'],1)
    def test_member_corruption_cli_no_partial_export(self):
        src=self.d/'src';src.mkdir();(src/'packet').mkdir()
        name='basket.jsonl.gz';(src/'packet'/name).write_bytes(b'broken')
        (src/'manifest.json').write_text(json.dumps({'files':{'train.jsonl':{'sha256':'a'*64,'rows':1},'validation.jsonl':{}},'members':{name:{'sha256':'b'*64,'split':'train'}}}))
        out=self.d/'dist';p=subprocess.run([sys.executable,'-B',str(make.HERE/'make.py'),'export',str(out),'--packet',str(src)],capture_output=True)
        self.assertNotEqual(p.returncode,0);self.assertFalse((out/'train.jsonl').exists())
    def test_tampered_target_rejected_even_rehashed(self):
        r,_,_=make.build('choir',make.stories()['choir'],(0,0,0,0,0),0)
        r['target']['first_step']='Invented payment completed.'
        p=self.write('train.jsonl',[r]);(self.d/'manifest.json').write_text(json.dumps({'files':{'train.jsonl':{'sha256':make.sha(p.read_bytes()),'rows':1}}}))
        with self.assertRaisesRegex(ValueError,'inconsistent'):audit.audit(self.d)
    def test_zero_test_keys_in_projection(self):
        row,_,_=make.build('choir',make.stories()['choir'],(1,0,3,3,2),0)
        self.assertIsInstance(row['observation'],str)
        self.assertNotIn(row['case_id'],row['observation'])
        self.assertEqual(set(row['target']),{'intent','first_step','rationale','abstain'})
if __name__=='__main__':unittest.main()

