import copy,json,sys,tempfile,unittest
from pathlib import Path
from assemble import sha1blob,verify
from candidate import atlas,lines,pair
class Tests(unittest.TestCase):
    def test_tamper(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);(p/'f').write_bytes(b'forged')
            with self.assertRaisesRegex(ValueError,'blob mismatch'):verify(p,{'f':sha1blob(b'original')})
            (p/'f').write_bytes(b'original');verify(p,{'f':sha1blob(b'original')})
    def test_symlink(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);(p/'x').symlink_to(p/'missing')
            with self.assertRaisesRegex(ValueError,'symlink'):verify(p,{})
    def test_fifo(self):
        import os
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);os.mkfifo(p/'orphan')
            with self.assertRaisesRegex(ValueError,'special file'):verify(p,{})
    def test_missing(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaisesRegex(ValueError,'missing'):verify(Path(t),{'x':'f'*40})
    def test_extra(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t)/'x').touch()
            with self.assertRaisesRegex(ValueError,'unexpected'):verify(Path(t),{})
    def test_atlas_missing(self):
        with self.assertRaisesRegex(ValueError,'atlas'):atlas((ROOT/'brief/ATLAS.md').read_text().replace('| 30.4 |','| 30.3 |'))
    def test_annual_wrong_section(self):
        import re
        s=(ROOT/'brief/ATLAS.md').read_text()
        with self.assertRaisesRegex(ValueError,'annual'):atlas(re.sub(r'(92\.md\) \| )\d\d',r'\g<1>31',s,count=1))
    def test_story_missing(self):
        with self.assertRaisesRegex(ValueError,'story'):atlas((ROOT/'brief/ATLAS.md').read_text().replace('ОПЫТ 08','ОПЫТ 07'))
    def test_attempt_missing(self):
        with self.assertRaisesRegex(ValueError,'missing'):pair(PLAN,ACT[:-1])
    def test_duplicate(self):
        with self.assertRaisesRegex(ValueError,'duplicate'):pair(PLAN,ACT[:-1]+ACT[:1])
    def test_fake_weight_success(self):
        a=copy.deepcopy(ACT);answer=next(x['output'] for x in a if x['status']=='ok');a[0].update(status='ok',output=answer,raw_output=json.dumps(answer))
        with self.assertRaisesRegex(ValueError,'full-model'):pair(PLAN,a)
    def test_incomplete_success(self):
        a=copy.deepcopy(ACT);record=next(x for x in a if x['status']=='ok')
        del record['output']['rationale']
        record['raw_output']=json.dumps(record['output'])
        with self.assertRaisesRegex(ValueError,'output'):pair(PLAN,a)
    def test_duplicate_attempt_id(self):
        a=copy.deepcopy(ACT);a[1]['attempt_id']=a[0]['attempt_id']
        with self.assertRaisesRegex(ValueError,'duplicate attempt_id'):pair(PLAN,a)
    def test_raw_normalized_mismatch(self):
        a=copy.deepcopy(ACT);record=next(x for x in a if x['status']=='ok')
        answer=dict(record['output'],rationale='Different fictional rationale')
        record['raw_output']=json.dumps(answer)
        with self.assertRaisesRegex(ValueError,'raw_output/output mismatch'):pair(PLAN,a)
    def test_negative_latency(self):
        a=copy.deepcopy(ACT);a[0]['latency_ms']=-0.001
        with self.assertRaisesRegex(ValueError,'latency_ms'):pair(PLAN,a)
    def test_honest_frozen_plan(self):
        self.assertEqual(pair(PLAN,ACT,PUBLIC)['states'],dict(ok=11,abstained=3,error=10,blocked=96))
    def test_raw_boolean_number_not_equivalent(self):
        a=copy.deepcopy(ACT);r=next(x for x in a if x['status']=='ok')
        r['raw_output']=json.dumps(dict(r['output'],abstain=0))
        with self.assertRaisesRegex(ValueError,'raw_output.abstain'):pair(PLAN,a)
    def test_nonfinite_latency(self):
        for v in (float('nan'),float('inf'),True):
            a=copy.deepcopy(ACT);a[0]['latency_ms']=v
            with self.assertRaisesRegex(ValueError,'latency_ms'):pair(PLAN,a)
    def test_duplicate_raw_json_key(self):
        a=copy.deepcopy(ACT);r=next(x for x in a if x['status']=='ok');r['raw_output']=r['raw_output'][:-1]+',"abstain":false}'
        with self.assertRaisesRegex(ValueError,'malformed JSON'):pair(PLAN,a)
    def test_abstention_disagrees(self):
        a=copy.deepcopy(ACT);next(x for x in a if x['status']=='abstained')['status']='ok'
        with self.assertRaisesRegex(ValueError,'abstention mismatch'):pair(PLAN,a)
    def test_failed_row_with_accepted_output(self):
        a=copy.deepcopy(ACT);next(x for x in a if x['status']=='ok')['status']='invalid'
        with self.assertRaisesRegex(ValueError,'failed attempt'):pair(PLAN,a)
    def test_unsupported_event_ref(self):
        a=copy.deepcopy(ACT);a[0]['event_refs']=['not-from-any-world']
        with self.assertRaisesRegex(ValueError,'selection-world'):pair(PLAN,a)
    def test_wrong_public_world(self):
        p=copy.deepcopy(PLAN);p[0]['world_id']='unrelated_world'
        with self.assertRaisesRegex(ValueError,'observation/world'):pair(p,ACT,PUBLIC)
    def test_optional_proposal_is_checked(self):
        a=copy.deepcopy(ACT);r=next(x for x in a if x['status']=='ok')
        r['output']['proposal']=dict(goals=['a'],resources=[],steps=['b'],prerequisites=[],permissions=[],success=['c'],stop=['d'])
        r['raw_output']=json.dumps(r['output'])
        self.assertEqual(pair(PLAN,a)['states']['ok'],11)
        r['output']['proposal']['steps']=[];r['raw_output']=json.dumps(r['output'])
        with self.assertRaisesRegex(ValueError,'output.proposal.steps'):pair(PLAN,a)
    def test_jsonl_duplicate_key(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'input';p.write_bytes(b'{"x":1,"x":2}\n')
            with self.assertRaisesRegex(ValueError,'duplicate JSON key'):lines(p)
    def test_jsonl_nonfinite(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'input'
            for bad in (b'NaN',b'1e999'):
                p.write_bytes(b'{"x":'+bad+b'}\n')
                with self.assertRaisesRegex(ValueError,'nonfinite'):lines(p)
    def test_jsonl_missing_terminator(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'input';p.write_bytes(b'{"x":1}')
            with self.assertRaisesRegex(ValueError,'unterminated'):lines(p)
    def test_jsonl_row_limit(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'input';p.write_bytes(b'{}\n'*20001)
            with self.assertRaisesRegex(ValueError,'row limit'):lines(p)
    def test_jsonl_byte_limit(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'input'
            with p.open('wb') as f:f.truncate(8*1024*1024+1)
            with self.assertRaisesRegex(ValueError,'byte limit'):lines(p)
    def test_jsonl_utf8(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'input';p.write_bytes(bytes([255,10]))
            with self.assertRaises(UnicodeDecodeError):lines(p)
    def test_bad_public_type(self):
        public=copy.deepcopy(PUBLIC);public[0]['observation']=17
        with self.assertRaisesRegex(ValueError,'observation: text'):pair(PLAN,ACT,public)
    def test_revision(self):
        a=copy.deepcopy(ACT);a[0]['model_revision']='different'
        with self.assertRaisesRegex(ValueError,'origin'):pair(PLAN,a)
    def test_cost(self):
        a=copy.deepcopy(ACT);a[0]['cost']['minor']=1
        with self.assertRaisesRegex(ValueError,'spend'):pair(PLAN,a)
    def test_empty_rule(self):
        a=copy.deepcopy(ACT);next(x for x in a if x['status']=='ok')['output']=None
        with self.assertRaisesRegex(ValueError,'empty success'):pair(PLAN,a)
if __name__=='__main__':
    ROOT=Path(sys.argv.pop(1));PLAN=lines(ROOT/'209/evidence/plan.jsonl');ACT=lines(ROOT/'209/evidence/attempts.jsonl');PUBLIC=lines(ROOT/'209/evidence/public.jsonl');unittest.main()
