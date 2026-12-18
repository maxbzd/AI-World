"""Packet/guard tests only. Does not import torch, touch a model or a private exam."""
import copy,json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import packet as g, train as t
D=Path(os.getenv('DATA246',str(g.HERE/'data')))
def fixture():
    return {s:g.payload(s,D) for s in g.PINS}
def receipt(data):
    f=g.partitions(data)
    return dict(schema='246-clearance-v1',input_sha256=g.PINS,coverage=['open12','open192','held_out','translations','world_ancestry','semantic_equivalence'],exclude_families=[],remaining_reviewed=sorted(f),verdict='cleared_after_exclusions')
class Tests(unittest.TestCase):
    def clear(self,d,r):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'review.json';p.write_text(g.canon(r));return g.cleared(d,p,g.hashed(p))
    def test_pinned(self):
        d=fixture();self.assertEqual([40,16],list(map(len,d.values())));self.assertEqual(28,len(g.partitions(d)))
    def test_cross_family(self):
        d=fixture();d['validation'][0]['family_id']=d['train'][0]['family_id']
        with self.assertRaisesRegex(ValueError,'overlap'):g.partitions(d)
    def test_cross_world(self):
        d=fixture();d['validation'][0]['world_group']=d['train'][0]['world_group']
        with self.assertRaisesRegex(ValueError,'overlap'):g.partitions(d)
    def test_duplicate_observation(self):
        d=fixture();d['validation'][0]['observation']=d['train'][0]['observation'].upper()
        with self.assertRaisesRegex(ValueError,'overlap'):g.partitions(d)
    def test_drop_translation(self):
        d=fixture();d['validation'].pop()
        with self.assertRaisesRegex(ValueError,'translation'):g.partitions(d)
    def test_duplicate_record(self):
        d=fixture();d['train'].append(d['train'][0])
        with self.assertRaisesRegex(ValueError,'case identity'):g.partitions(d)
    def test_no_benchmark_substitution(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);(p/'train.jsonl').write_text('{"variant":"open","split":"train"}')
            with self.assertRaisesRegex(ValueError,'unapproved train'):g.payload('train',p)
    def test_future_field(self):
        d=fixture();d['train'][0]['future']='present'
        with self.assertRaisesRegex(ValueError,'fields'):g.partitions(d)
    def test_review_missing_family(self):
        d=fixture();r=receipt(d);r['remaining_reviewed'].pop()
        with self.assertRaisesRegex(ValueError,'custodian coverage'):self.clear(d,r)
    def test_review_overlap(self):
        d=fixture();r=receipt(d);r['exclude_families'].append(r['remaining_reviewed'][0])
        with self.assertRaisesRegex(ValueError,'custodian coverage'):self.clear(d,r)
    def test_review_narrow(self):
        d=fixture();r=receipt(d);r['coverage'].remove('open192')
        with self.assertRaisesRegex(ValueError,'custodian scope'):self.clear(d,r)
    def test_review_tampered(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'receipt';p.write_text('{}')
            with self.assertRaisesRegex(ValueError,'receipt/hash'):g.cleared(fixture(),p,'a'*64)
    def test_retire_translation(self):
        d=fixture();r=receipt(d);fid=d['train'][0]['family_id'];r['exclude_families']=[fid];r['remaining_reviewed'].remove(fid)
        out=self.clear(d,r);self.assertEqual((38,16),tuple(map(len,out.values())));self.assertNotIn(fid,g.partitions(out))
    def test_retire_complete_validation(self):
        d=fixture();r=receipt(d);r['exclude_families']=[k for k,v in g.partitions(d).items() if v=='validation']
        r['remaining_reviewed']=list(set(r['remaining_reviewed'])-set(r['exclude_families']))
        with self.assertRaisesRegex(ValueError,'not enough'):self.clear(d,r)
    def test_original_weight_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);(p/'qwen.gguf').write_bytes(b'GGUF')
            with self.assertRaisesRegex(ValueError,'original snapshot only'):g.snapshot(p)
    def test_memory_gate(self):
        with patch.object(g,'free_memory',return_value=31*g.GIB):
            with self.assertRaisesRegex(ValueError,'32 GiB'):g.resources(g.HERE)
    def test_disk_gate(self):
        with patch.object(g,'free_memory',return_value=33*g.GIB),patch.object(g.shutil,'disk_usage',return_value=type('Free',(),{'free':g.GIB})()):
            with self.assertRaisesRegex(ValueError,'2 GiB'):g.resources(g.HERE)
    def test_mask(self):
        t.check_mask([1,2,3,4],[-100,-100,3,4],[1,2],[3,4])
        for y in ([1,-100,3,4],[-100,-100,-100,-100],[-100,-100,3]):
            with self.assertRaisesRegex(ValueError,'response-only'):t.check_mask([1,2,3,4],y,[1,2],[3,4])
    def test_tokenizer_boundaries(self):
        class Tok:
            eos_token_id=9;all_special_tokens=['<end>']
            def apply_chat_template(self,rows,**kwargs):return [1,2]
            def encode(self,text,**kwargs):return [3,4]
        row=fixture()['train'][0];tok=Tok();_,x,y,n=t.encode(tok,row);self.assertEqual((x,y,n),([1,2,3,4,9],[-100,-100,3,4,9],2))
        row['observation']='<end>'
        with self.assertRaisesRegex(ValueError,'role token'):t.encode(tok,row)
    def test_length_no_truncate(self):
        class Tok:
            eos_token_id=9;all_special_tokens=[]
            def apply_chat_template(self,*args,**kw):return [1]*1023
            def encode(self,*args,**kw):return [4]
        with self.assertRaisesRegex(ValueError,'overlength'):t.encode(Tok(),fixture()['train'][0])
    def test_shape_is_not_intelligence(self):
        self.assertFalse(t.decode_shape('null'));self.assertFalse(t.decode_shape('{"abstain":"false"}'))
        self.assertTrue(t.decode_shape(g.canon(fixture()['train'][0]['target'])))
    def test_user_entrypoint(self):
        cmd=[sys.executable,'-B',str(g.HERE/'packet.py')];r=subprocess.run(cmd+['data','--data',str(D)],capture_output=True)
        self.assertEqual(r.returncode,0);self.assertIs(json.loads(r.stdout)['cleared_for_training'],False)
        for action in ['preflight','run']:
            r=subprocess.run(cmd+[action,'--data',str(D)],capture_output=True);self.assertEqual(r.returncode,2);self.assertIn(b'private new output',r.stderr)
    def test_hash_algorithms(self):
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'x';p.write_bytes(b'abc');self.assertEqual(g.hashed(p,'sha1'),hashlib.sha1(b'blob 3\x00abc').hexdigest())
if __name__=='__main__':unittest.main()
