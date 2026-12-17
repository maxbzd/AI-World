import copy, hashlib, json, tempfile, unittest
from pathlib import Path
import validate as v
class Registry(unittest.TestCase):
    @classmethod
    def setUpClass(c):
        c.reg=v.load(v.ROOT/"registry.json");c.plan=v.load(v.ROOT/"plan.json");c.witness=v.load(v.ROOT/"hub-witness.json");c.pilot=v.load(v.ROOT/"pilot202.json")
    def check(self,reg=None):return v.validate_registry(self.reg if reg is None else reg,self.plan,self.witness,self.pilot)
    def mutate(self,fn):
        r=copy.deepcopy(self.reg);fn(r)
        with self.assertRaises(ValueError):self.check(r)
    def test_production(self):self.assertEqual(len(self.check()),10)
    def test_missing(self):self.mutate(lambda r:r["profiles"].pop())
    def test_duplicate(self):self.mutate(lambda r:r["profiles"].append(r["profiles"][0]))
    def test_rev(self):self.mutate(lambda r:r["profiles"][0].update(revision="0"*40))
    def test_rights(self):self.mutate(lambda r:r["profiles"][0].update(advertised_license="gemma"))
    def test_false_approval(self):self.mutate(lambda r:r["profiles"][0]["terms"].update(training_approved=True))
    def test_template_repoint(self):self.mutate(lambda r:r["profiles"][1]["tokenizer"].update(templates=["README.md"]))
    def test_gated_forged(self):self.mutate(lambda r:r["profiles"][7]["access"].update(gate=False))
    def test_missing_tokenizer(self):self.mutate(lambda r:r["profiles"][2]["tokenizer"]["artifacts"].pop())
    def test_removed_adapter(self):self.mutate(lambda r:r["profiles"][6]["adapter_profiles"].clear())
    def test_changed_class(self):self.mutate(lambda r:r["profiles"][8].update(model_type="qwen3"))
    def test_missing_shard(self):self.mutate(lambda r:r["profiles"][0]["files"].pop(6))
    def test_lfs_digest(self):self.mutate(lambda r:next(f for f in r["profiles"][0]["files"] if f["algorithm"]=="sha256").update(digest="b"*64))
    def test_size(self):self.mutate(lambda r:r["profiles"][2]["files"][1].update(size=0))
    def test_base_link(self):self.mutate(lambda r:r["profiles"][1].update(comparison=r["profiles"][6]["comparison"]))
    def test_claim_exact_parent(self):self.mutate(lambda r:r["profiles"][3].update(training_parent_revision="a"*40))
    def test_force_adapter(self):self.mutate(lambda r:r["profiles"][1]["adapter_profiles"][0].update(eligible_to_attach=True))
    def test_false_verified(self):
        self.mutate(lambda r:next(f for f in r["profiles"][0]["files"] if f["path"].endswith("safetensors")).update(byte_check="verified_small_public_file",observed_sha256="0"*64))
    def test_snapshot_whole(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            f=[]
            for q,b,alg in [("model.safetensors",b"dummy-data","sha256"),("chat_template.jinja",b"fake-template","git-blob-sha1")]:
                (root/q).write_bytes(b)
                f.append(dict(path=q,size=len(b),algorithm=alg,digest=v.sha(b) if alg=="sha256" else v.blob(b)))
            self.assertEqual(v.verify_bytes(root,f),2)
            for x in f:
                q=root/x["path"];orig=q.read_bytes();q.write_bytes(b"x"*len(orig))
                with self.assertRaisesRegex(ValueError,"content digest mismatch"):v.verify_bytes(root,f)
                q.write_bytes(orig)
            (root/"extra.py").write_text("unused")
            with self.assertRaisesRegex(ValueError,"unexpected"):v.verify_bytes(root,f)
    def test_snapshot_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"f").write_bytes(b"x");(root/"link").symlink_to("f")
            with self.assertRaisesRegex(ValueError,"symlink"):v.verify_bytes(root,[dict(path="link",size=1,algorithm="sha256",digest=v.sha(b"x"))])
    def test_bad_path(self):
        for path in ("../p","/abs","a//b","a\\b","C:q","\x00","./a"):
            with self.subTest(path=path):self.assertFalse(v.safe(path))
    def test_semantics(self):
        e=v.eligibility(self.reg)["profiles"];self.assertTrue(all(not p["generation_approved"] and p["quality_rank"] is None for p in e))
        self.assertIn("access_not_granted",e[7]["blockers"])
        self.assertIn("not_a_generation_candidate",e[9]["blockers"])
        self.assertIn("causal_training_parent_not_established",e[3]["blockers"])
    def test_json_duplicates_nan(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"t"
            for text in ('{"a":1,"a":0}','{"x":NaN}'):
                p.write_text(text)
                with self.assertRaises(ValueError):v.load(p)
    def test_bind_synthetic(self):
        e=dict(base_repo="fixture/base",base_revision="a"*40,tokenizer_sha256="b"*64,adapter_sha256="c"*64,rights_reviewed=True)
        v.check_binding(e,dict(e))
        for k in e:
            with self.subTest(k=k),self.assertRaises(ValueError):v.check_binding(e,{**e,k:None})
if __name__=="__main__":unittest.main()
