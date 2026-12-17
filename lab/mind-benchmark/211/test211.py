import copy
import json
import unittest
from bench211 import corpus, HERE, NAMES, Refusal, bundle, check, decode, digest, exposures, index, join, read, rows, schema
from legacy import convert
from tempfile import TemporaryDirectory
from pathlib import Path
from shutil import copytree

FIX=HERE/"fixtures"/"bundle"

class FormatTests(unittest.TestCase):
    def setUp(self):
        self.d={k:rows(k,read(FIX/(k+".jsonl"))) for k in NAMES}
        self.a=self.d["attempts"][0]
    def reject(self):
        with self.assertRaises(ValueError): join(self.d)
    def test_baseline_denominator(self):
        r=join(self.d)
        self.assertEqual((r["planned"],r["primary_ok"],r["missing"],r["unscored"]),(2,1,1,1))
        self.assertIsNone(r["quality_verdict"]);self.assertFalse(r["launch_authorization"])
    def test_repeated(self):
        m=digest(read(FIX/"manifest.json"));p=digest(read(FIX/"plan.jsonl"))
        self.assertEqual(bundle(FIX,m,p),bundle(FIX,m,p))
    def test_projection(self):
        for row in exposures(self.d["public"]): self.assertEqual(set(row),{"observation","allowed_tools"})
    def test_duplicates(self):
        for k in NAMES:
            with self.subTest(k=k):
                d=copy.deepcopy(self.d);d[k]+=d[k][:1]
                with self.assertRaises(ValueError): join(d)
    def test_unknown(self):
        self.a["case_id"]="unknown";self.reject()
    def test_wrong_run(self):
        self.a["run_id"]="other";self.reject()
    def test_false_success(self):
        self.a["output"]=None;self.reject()
    def test_fake_revision(self):
        self.a["model_revision"]="not pinned";self.reject()
    def test_fake_actor(self):
        self.a["actor"]="rules";self.reject()
    def test_unframed_tail(self):
        for cut in (1,8):
            with self.assertRaises(ValueError): rows("public",read(FIX/"public.jsonl")[:-cut])
    def test_duplicate_json_keys(self):
        with self.assertRaises(ValueError): decode('{"a":{"b":1,"b":2}}')
    def test_nonfinite(self):
        for bad in ("1e309","NaN","-Infinity"):
            with self.assertRaises(ValueError): decode('{"x":'+bad+'}')
    def test_scores_must_link_original(self):
        self.d["scores"][0]["evidence_ref"]="bogus";self.reject()
    def test_abstention_is_not_ok(self):
        self.a["output"]["abstain"]=True;self.a["raw_output"]=json.dumps(self.a["output"]);self.reject()
    def test_untouched_raw(self):
        self.a["raw_output"]="{}";self.reject()
    def test_raw_type_confusion(self):
        self.a["raw_output"]=json.dumps(dict(self.a["output"],abstain=0));self.reject()
    def test_no_substitution(self):
        fallback=dict(self.a,attempt_id="fixed",actor="rules",fallback_for="a1")
        self.a.update(status="timeout",raw_output=None,output=None)
        self.d["attempts"].append(fallback);self.d["scores"]=[]
        r=join(self.d);self.assertEqual((r["primary_ok"],r["fallback_rows"],r["missing"]),(0,1,1))
        self.d["scores"]=[dict(rows("scores",read(FIX/"scores.jsonl"))[0],evidence_ref="fixed")]
        self.reject()
    def test_orphan_fallback(self):
        self.a["fallback_for"]="missing";self.reject()
    def test_cycle(self):
        self.d["worlds"][0]["parent_id"]="w1";self.reject()
    def test_unknown_fields(self):
        self.d["public"][0]["rubric"]="do not expose"
        with self.assertRaises(ValueError): check(schema("public"),self.d["public"][0])
    def test_offset_required(self):
        m=decode(read(FIX/"manifest.json"));m["created_at"]="2026-12-17"
        with self.assertRaises(ValueError):check(schema("manifest"),m)
    def test_wrong_digest(self):
        with self.assertRaises(ValueError):bundle(FIX,"0"*64,digest(read(FIX/"plan.jsonl")))
        with self.assertRaises(ValueError):bundle(FIX,digest(read(FIX/"manifest.json")),"0"*64)
    def test_artifact_corrupt(self):
        with TemporaryDirectory() as d:
            dest=Path(d)/"b";copytree(FIX,dest);(dest/"scores.jsonl").write_bytes(b"")
            with self.assertRaises(ValueError):bundle(dest,digest(read(FIX/"manifest.json")),digest(read(FIX/"plan.jsonl")))
    def test_legacy(self):
        for s,n,k in [("203",16,"public"),("204",6,"attempts"),("207",3,"attempts")]:
            r=convert(s,HERE/"fixtures"/"legacy"/s); self.assertEqual(len(r[k]),n)
            self.assertFalse(r["eligible_for_new_comparison"]);self.assertIsNone(r["v2_denominator"])
            if s=="203":self.assertNotIn("rubric",r[k][0]);self.assertIn("rubric",r["legacy_oracle"][0])
            if s=="204":self.assertEqual(sum(x["original"]["status"]=="invalid_output" for x in r[k]),4)
    def test_legacy_pin(self):
        with TemporaryDirectory() as d:
            (Path(d)/"evidence.json").write_text("{}")
            with self.assertRaises(ValueError): convert("204",Path(d))
    def test_corpus_alignment(self):
        self.assertEqual(len(corpus(self.d["public"],self.d["dev-key"],True)),2)
        with self.assertRaises(ValueError):corpus(self.d["public"],[],True)
        self.d["dev-key"][1]["family_id"]="other"
        with self.assertRaises(ValueError):corpus(self.d["public"],self.d["dev-key"],True)
    def test_foreign_event(self):
        self.a["event_refs"]=["outside-world"];self.reject()
    def test_hash_width(self):
        p=self.d["plan"][0];p["adapter_sha256"]="0"*64+"\n"
        with self.assertRaises(ValueError): check(schema("plan"),p)
    def test_over_limit(self):
        with self.assertRaises(ValueError): rows("public",b"\n"*20001)
        with self.assertRaises(ValueError): rows("public",b" "*8388609)
    def test_bool_not_repeat(self):
        p=self.d["plan"][0];p["repeat"]=True
        with self.assertRaises(ValueError):check(schema("plan"),p)
    def test_both_missing_originals(self):
        self.d["attempts"]=[];self.d["scores"]=[];r=join(self.d)
        self.assertEqual((r["planned"],r["missing"],r["primary_ok"]),(2,2,0))
    def test_legitimate_abstention(self):
        self.a["output"]["abstain"]=True
        self.a.update(status="abstained",raw_output=json.dumps(self.a["output"]))
        self.assertEqual(join(self.d)["abstained"],1)
    def test_no_grading_without_oracle(self):
        self.d["dev-key"]=[]; self.reject()
    def test_mismatched_plan_seed(self):
        self.a["seed"]+=1;self.reject()
    def test_adapter_provenance(self):
        self.a["adapter_sha256"]="a"*64;self.reject()
    def test_cross_slot_fallback(self):
        self.a["fallback_for"]="other-slot"; self.a["case_id"]="c2"; self.reject()
    def test_world_belongs_to_case(self):
        self.d["worlds"].append(dict(self.d["worlds"][0],world_id="new"))
        self.d["plan"][0]["world_id"]="new";self.reject()
