"""Independent negative controls; artificial authorities and artifacts are never accepted as live."""
import copy,json,unittest
from datetime import datetime,timezone,timedelta
import gate242 as g
A=g.A; C=A['code']; S,R='result236/state.json','result236/receipt.json'
NOW=datetime.fromisoformat(A['validity']['review_as_of_utc'])+timedelta(seconds=5)
plan=dict(script_sha256=C['runner_sha256'],runner_sha=A['pins']['236'],transport_sha=A['pins']['235'],model_rev=C['revision'],public_sha256=C['inputs_sha256'],private=True,dedicated=True,internet=False,paid_fallback=False,price_minor=0,accelerator='T4',devices=1,state='new',trial_index=1,retry=0,wall_seconds=1800,max_primary=12,gpu_seconds_cap=1800,credential_in_worker=False,service_enforced=True,owner_condition='simulated',intent_ledger='synthetic-only')
def specimen():
    ids=[x['id'] for x in C['cases']];s=dict(schema=1,runner_sha256=C['runner_sha256'],model=C['model'],revision=C['revision'],public_sha256=C['inputs_sha256'],weights_verified=True,status='complete',reason='complete',case_ids=ids,started=ids.copy(),primary=[],unpriced_attempts=[],attempts=[])
    for x in C['cases']:
        raw='synthetic '+x['id']
        s['primary'].append(dict(case_id=x['id'],raw_text=raw,token_ids=[11,151645],stop_reason='eos',input_sha256=x['input_sha256'],prompt_sha256=x['prompt_sha256']))
        s['unpriced_attempts'].append(dict(case_id=x['id'],raw_output=raw,run_id='open236-v1',attempt_id='open236-v1:'+x['id'],model_revision=C['revision'],method_id=C['model']+'@free',repeat=0,seed=209,actor='real_model',event_refs=[]))
    s['billing']=dict(allowed_job_budget={'currency':'USD','minor':0},observed_local_external_charge=None,provider_charge=None,provider_gpu_seconds=None,provider_status='unknown_external_evidence_required')
    return s
def pack(s):
    b=g.canon(s);r=g.canon(dict(schema=1,state_sha256=g.sha(b),runner_sha256=C['runner_sha256'],state_bytes=len(b),status=s['status']))
    files={S:b,R:r};source=dict(ref='synthetic/review',version=13,session=42,intent='simulated-244-one')
    return source, files, {**source,'hashes':{k:g.sha(v) for k,v in files.items()}}
class Tests(unittest.TestCase):
    def test_valid_only_locally(self):
        self.assertEqual(g.local_plan('offline-synthetic',plan,NOW),'LOCAL_SIMULATION_ONLY')
        self.assertEqual(g.simulated_outputs('offline-synthetic',*pack(specimen()))['rows'],12)
        for mode in ('live','Kaggle','cloud',''):
            with self.assertRaisesRegex(g.Reject,'NO_SUBMIT'):g.local_plan(mode,plan,NOW)
            with self.assertRaisesRegex(g.Reject,'NO_SUBMIT'):g.simulated_outputs(mode,*pack(specimen()))
    def test_review_times(self):
        for date in (NOW-timedelta(days=1),NOW+timedelta(days=1)):
            with self.assertRaisesRegex(g.Reject,'stale review'):g.local_plan('offline-synthetic',plan,date)
    def test_constraints(self):
        for key,value in [('script_sha256','x'),('runner_sha','x'),('transport_sha','x'),('model_rev','x'),('public_sha256','x'),('private',False),('dedicated',False),('accelerator',None),('devices',True),('devices',2),('wall_seconds',None),('wall_seconds',1801),('gpu_seconds_cap',3601),('max_primary',13),('trial_index',2),('state','unknown_after_lost_reply'),('retry',1),('price_minor',None),('price_minor',False),('paid_fallback',True),('service_enforced',False),('credential_in_worker',True),('internet',True)]:
            with self.subTest(key=key,value=value),self.assertRaisesRegex(g.Reject,key):g.local_plan('offline-synthetic',dict(plan,**{key:value}),NOW)
    def test_identity(self):
        for key,value in [('version',12),('session',13),('intent','previous'),('ref','other/else')]:
            a,b,c=pack(specimen());a[key]=value
            with self.subTest(key=key),self.assertRaisesRegex(g.Reject,'service identity'):g.simulated_outputs('offline-synthetic',a,b,c)
    def test_content(self):
        for mut,reason in [
            (lambda s:s['billing'].update(provider_charge={'currency':'USD','minor':0}),'billing provenance'),
            (lambda s:s['billing'].update(provider_gpu_seconds=0),'billing provenance'),
            (lambda s:s['primary'].clear(),'coverage'),(lambda s:s['primary'][0].update(raw_text=' '),'empty'),
            (lambda s:s['primary'][0].update(token_ids=[]),'empty'),(lambda s:s['primary'][0].update(token_ids=[True]),'empty'),
            (lambda s:s['primary'][0].update(token_ids=[15]),'stop reason'),
            (lambda s:s['primary'][0].update(input_sha256='0'*64),'row binding'),
            (lambda s:s['unpriced_attempts'][0].update(event_refs=['not-performed']),'attempt'),
            (lambda s:s['unpriced_attempts'][0].update(raw_output='foreign'),'attempt'),
            (lambda s:s.update(status='blocked'),'not complete'),(lambda s:s.update(revision='x'),'profile')]:
            s=specimen();mut(s)
            with self.subTest(reason=reason),self.assertRaisesRegex(g.Reject,reason):g.simulated_outputs('offline-synthetic',*pack(s))
    def test_prior_and_foreign_bytes(self):
        a,b,c=pack(specimen());s=specimen();s['primary'][0]['raw_text']='old';old=pack(s)[1]
        for name in (S,R):
            with self.subTest(name=name),self.assertRaisesRegex(g.Reject,'independent digest'):g.simulated_outputs('offline-synthetic',a,dict(b,**{name:old[name]}),c)
        with self.assertRaisesRegex(g.Reject,'receipt'):
            g.simulated_outputs('offline-synthetic',a,dict(b,**{R:old[R]}),dict(c,hashes={**c['hashes'],R:g.sha(old[R])}))
    def test_intention_to_measure(self):
        s=specimen();s.update(status='partial',reason='interrupted',started=s['started'][:3],primary=s['primary'][:2],unpriced_attempts=s['unpriced_attempts'][:1],attempts=[])
        s['primary'][1]['raw_text']=''
        c=g.counts('offline-synthetic',*pack(s))
        self.assertEqual([c[k] for k in ('planned','started','raw_records','nonempty_text_with_tokens','unstarted','started_without_primary')],[12,3,2,1,9,1])
        self.assertEqual((c['unpriced_classifications'],c['strict_priced_rows']),(1,0));self.assertFalse(c['remote_job_observed']);self.assertIsNone(c['external_charge_observed'])
        s.update(status='blocked',reason='no_device',started=[],primary=[],unpriced_attempts=[])
        c=g.counts('offline-synthetic',*pack(s))
        self.assertEqual((c['planned'],c['started'],c['raw_records'],c['unstarted']),(12,0,0,12))
        with self.assertRaisesRegex(g.Reject,'not complete'):g.simulated_outputs('offline-synthetic',*pack(s))
        bad=specimen();bad['primary'][0]['token_ids']=[True]
        with self.assertRaisesRegex(g.Reject,'invalid raw evidence'):g.counts('offline-synthetic',*pack(bad))
        with self.assertRaisesRegex(g.Reject,'nonfinite'):g.strict_json(b'{"x":1e999}')
    def test_no_real_authority(self):
        self.assertFalse(A['external_admitted']);self.assertTrue(all(x is None for x in A['facts'].values()))
        self.assertIsNone(A['owner']['consumption_verified']);self.assertIsNone(A['outcome']['observed_future_charge'])
if __name__=='__main__':unittest.main()
