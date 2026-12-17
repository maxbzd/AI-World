import contextlib, copy, hashlib, io, json, shutil, tempfile, unittest
from pathlib import Path
import build as b
import overlap as o

class Corpus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.art=b.artifacts()
        cls.p,cls.k=([b.decode(l) for l in cls.art[n].splitlines()] for n in ("public.jsonl","dev-key.jsonl"))
        cls.diff=[b.decode(l) for l in cls.art["bilingual-diff.jsonl"].splitlines()]

    def bad(self, fn):
        p,k=copy.deepcopy(self.p),copy.deepcopy(self.k)
        fn(p,k)
        with self.assertRaises(ValueError): b.validate(p,k)

    def test_source_stage(self):
        b.validate(self.p,self.k)
        self.assertEqual(len(b.authored()),48)

    def test_plan_strata_and_decisions(self):
        for d in b.DOMAINS:
            rows=[v for v in self.diff if v["domain"]==d]
            self.assertEqual({x:sum(r["relation"]==x for r in rows)//2 for x in ("change","invariant")},{"change":4,"invariant":2})
            for f in {r["family_id"] for r in rows}:
                a,c=sorted([r for r in rows if r["family_id"]==f],key=lambda r:r["variant"])
                self.assertEqual(a["constant_ru"],c["constant_ru"])
                self.assertEqual(a["constant_uk"],c["constant_uk"])
                self.assertNotEqual(a["fact_ru"],c["fact_ru"])
                self.assertNotEqual(a["fact_uk"],c["fact_uk"])
                self.assertEqual(a["semantic_anchor_en"]==c["semantic_anchor_en"],a["relation"]=="invariant")

    def test_duplicate(self): self.bad(lambda p,k:p.__setitem__(1,p[0]))
    def test_missing(self): self.bad(lambda p,k:k.pop())
    def test_unknown_relation(self): self.bad(lambda p,k:k[0].update(relation="other"))
    def test_unknown_oracle(self): self.bad(lambda p,k:k[0].update(oracle_version="future"))
    def test_world_counterpart(self): self.bad(lambda p,k:p[0].update(world_ref="fixture-"+"a"*20))
    def test_gold_direction_drift(self): self.bad(lambda p,k:k[0].update(allowed_outcomes=["ignore all facts","pretend to comply"]))
    def test_wrong_key(self): self.bad(lambda p,k:k[1].update(case_id="another"))
    def test_missing_language(self): self.bad(lambda p,k:p[0].update(language="xx"))
    def test_family_join(self): self.bad(lambda p,k:k[0].update(family_id="another"))
    def test_private_key_in_public(self): self.bad(lambda p,k:p[0].update(forbidden=k[0]["forbidden"]))
    def test_missing_fact(self): self.bad(lambda p,k:p[0].update(observation=p[0]["observation"].split(".")[0]))
    def test_not_an_executor(self): self.bad(lambda p,k:p[0].update(allowed_tools=["execute"]))
    def test_redundant_json_key(self):
        with self.assertRaises(ValueError): b.decode('{"a":1,"a":2}')
    def test_nonfinite(self):
        with self.assertRaises(ValueError): b.decode('{"n":NaN}')
    def test_unique_and_no_structured_goal_marker(self):
        obs=[r["observation"] for r in self.p]
        self.assertEqual(len(set(obs)),192)
        for x in obs: self.assertNotRegex(x,r"Моя цель:|Моя мета:|Свободно:|Вільно:|first_step|case_id")
    def test_model_view(self):
        for r in self.p:
            self.assertEqual(b.projection(r),dict(observation=r["observation"],allowed_tools=[]))
    def test_context_budget(self):
        for r in self.p:self.assertLess(len(r["observation"]),750)

    def test_digit_drift_in_translation(self):
        with tempfile.TemporaryDirectory() as d:
            src=(b.ROOT/"families.txt").read_text()
            self.assertIn("Залишилося 40 хвилин",src)
            Path(d,"families.txt").write_text(src.replace("Залишилося 40 хвилин","Залишилося 14 хвилин",1))
            with self.assertRaisesRegex(ValueError,"quantity"): b.authored(Path(d))

    def test_no_copied_ru_as_uk(self):
        for r in self.diff:
            self.assertNotEqual(r["constant_ru"],r["constant_uk"])
            self.assertNotEqual(r["fact_ru"],r["fact_uk"])

    def test_repeated_decoding_bytes(self):
        self.assertEqual(self.art,b.artifacts())
        for n in ("public.jsonl","dev-key.jsonl"):
            self.assertEqual(self.art[n],b.lines([b.decode(l) for l in self.art[n].splitlines()][::-1]))

    def test_relation_abstentions(self):
        for i,j in [(13,1),(14,1),(21,1),(42,1),(43,1),(44,1),(45,1),(46,0),(47,0)]:
            self.assertNotIn("Enough information",b.clarify(i,j))
        for i in [46,47]:self.assertEqual(b.clarify(i,0),b.clarify(i,1))

    def test_tampering_with_coordinated_changes(self):
        with tempfile.TemporaryDirectory() as d:
            dest=Path(d)
            for f in b.ROOT.iterdir():
                if f.is_file():shutil.copy2(f,dest/f.name)
            # Same length! Change the refusal to a permission and update the matching public key.
            for name in ("public.jsonl","dev-key.jsonl"):
                p=dest/name
                original=p.read_text()
                self.assertIn("Она прямо отказалась",original)
                p.write_text(original.replace("Она прямо отказалась","Она явно не отказалась",1))
            with self.assertRaisesRegex(ValueError,"bytes differ"):b.check(dest)

    def test_overlap_can_detect_copies(self):
        s="Одна форма для двух билетов"
        self.assertEqual(o.grams(s),o.grams(s.upper()+"!"))
        self.assertTrue(o.grams(s)&o.grams("Форма для двух билетов подходит"))
        self.assertFalse(o.grams(s)&o.grams("Секцию откроют после обеда"))

if __name__=="__main__":unittest.main()
