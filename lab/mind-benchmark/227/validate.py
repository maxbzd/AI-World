"""Validate sanitized deterministic CPU evidence; does not import torch or open held-out exams."""
import hashlib,json,sys,unittest
from pathlib import Path
from inputs import FILES
ROOT=Path(__file__).resolve().parent
def read(p):return json.loads(p.read_text())
class ReceiptTests(unittest.TestCase):
    def test_integrity(self):
        m=read(ROOT/"manifest.json")
        for name,h in m["artifacts"].items():
            self.assertEqual(hashlib.sha256((ROOT/name).read_bytes()).hexdigest(),h,name)
        self.assertEqual(m["inputs"],{k:list(v) for k,v in FILES.items()})
    def test_four_distinct_revisions(self):
        ds=self.reports()
        self.assertEqual(len({x['revision'] for x in ds}),4)
        self.assertEqual([x['profile'] for x in ds],read(ROOT/"train-recipe.json")["supported_fixture_profiles"])
    def reports(self):
        return [read(ROOT/"evidence"/("profile-%d.json"%i)) for i in range(4)]
    def test_training(self):
        for x in self.reports():
            with self.subTest(profile=x["profile"]):
                a=x["trial"]; self.assertEqual((a["step"],a["seen_rows"],a["validation_n"]),(4,32,16))
                self.assertEqual((a["zero_delta"],a["reload_delta"]),(0,0));self.assertGreater(a["logit_delta"],0)
                self.assertEqual(len(a["curve"]),4);self.assertTrue(all(z["gradient_preclip"]>0 for z in a["curve"]))
                self.assertNotEqual(x["shuffled_signature"],a["adapter_signature"])
                self.assertEqual(x["train_languages"],{"ru":16,"uk":16});self.assertEqual(x["train_sources"],{"203":16,"226":16})
                self.assertEqual(x["counts"],{"ok":1000,"overlength":0});self.assertFalse(x["dropped_by_language_and_intent"])
                self.assertFalse(x["validation_used_for_updates"]); self.assertTrue(x["resume_exact"])
    def test_negatives(self):
        for x in self.reports():
            self.assertEqual(len(x["controls"]),12)
            self.assertEqual(x["controls"]["changed_optimizer"],"checkpoint digest")
            self.assertEqual(x["controls"]["foreign_revision"],"adapter identity")
            self.assertEqual(x["controls"]["nonfinite"],"NaN gradient")
            self.assertIsNone(x["full_model_quality"]); self.assertFalse(x["approved_for_training"])
    def test_forecast(self):
        for p in read(ROOT/"resources.json")["profiles"]:
            self.assertGreater(p["indexed_weight_bytes_reported"],8_000_000_000)
            self.assertEqual(p["adapter_parameters_estimate"],8*(2*p["hidden"]+p["out_q"]+p["out_v"])*p["adapted_layers"])
            self.assertEqual(p["peak_gpu_bytes_measured"],None)
if __name__=="__main__": unittest.main()

