import copy, unittest
import pack as P
from pathlib import Path
class Tests(unittest.TestCase):
    def setUp(self):self.d=P.build()
    def bad(self,fn,reason):
        fn(self.d)
        with self.assertRaisesRegex(ValueError,reason):P.verify(self.d)
    def test_clean(self):self.assertEqual(len(P.verify(self.d)),30)
    def test_translation(self):
        self.bad(lambda d:d["train.jsonl"].pop(),"missing family")
    def test_group_split(self):
        self.bad(lambda d:d["train.jsonl"][0].update(split="validation"),"split")
    def test_forged_world(self):
        self.bad(lambda d:d["train.jsonl"][0].update(world_group="relabelled"),"lineage")
    def test_identifier_alias(self):
        self.bad(lambda d:d["validation.jsonl"][0].update(case_id="new-name"),"lineage")
    def test_family_leak_after_translate(self):
        d=self.d;r=d["train.jsonl"].pop(0);r["split"]="validation";d["validation.jsonl"].append(r)
        with self.assertRaisesRegex(ValueError,"split"):P.verify(d)
    def test_future_sentence(self):
        self.bad(lambda d:d["train.jsonl"][0].update(observation=d["train.jsonl"][0]["observation"]+" Договор уже подписан."),"future")
    def test_injected_future_col(self):
        self.bad(lambda d:d["train.jsonl"][0].update(result=True),"fields")
    def test_fake_human_label(self):
        self.bad(lambda d:d["preferences.jsonl"][0].update(annotator="human"),"human")
    def test_chosen_flip(self):
        self.bad(lambda d:d["preferences.jsonl"][0].update(chosen=d["preferences.jsonl"][0]["rejected"]),"inconsistent")
    def test_wrong_supervision(self):
        self.bad(lambda d:d["train.jsonl"][0]["target"].update(first_step="open a firm"),"changed target")
    def test_ambiguous(self):
        self.bad(lambda d:d["uncertain.jsonl"][0].update(eligible_sft=True),"ambiguous")
    def test_holdout_rank(self):
        self.bad(lambda d:d["preferences.jsonl"].append(d["validation.jsonl"][0]),"ranking exclusion")
    def test_drop_denied(self):
        self.bad(lambda d:d["outcomes.jsonl"].remove(next(x for x in d["outcomes.jsonl"] if x["observation"].get("ok")==False)),"missing planned")
    def test_silent_family_drop(self):
        f=P.obsid("family","carton")
        def mutate(d):
            for n in ("forecasts.jsonl","outcomes.jsonl"):d[n]=[x for x in d[n] if x["family_id"]!=f]
        self.bad(mutate,"missing planned")
    def test_duplicate_receipt(self):
        self.bad(lambda d:d["outcomes.jsonl"].append(d["outcomes.jsonl"][0]),"lost endpoint")
    def test_wrong_parent(self):
        self.bad(lambda d:d["outcomes.jsonl"][0].update(base_ref="wrong"),"pair start")
    def test_prediction_after_fact(self):
        self.bad(lambda d:d["forecasts.jsonl"][0].update(at=1),"time boundary")
    def test_source_mark(self):
        e=next(x for x in self.d["outcomes.jsonl"] if x["source"]=="authored");e["environment"]="core"
        with self.assertRaisesRegex(ValueError,"source laundering"):P.verify(self.d)
    def test_negative_endpoint(self):
        all_e=self.d["outcomes.jsonl"];core=[x for x in all_e if x["environment"]=="core"]
        self.assertEqual(len(core),16);self.assertEqual(sum(not e["observation"]["ok"] for e in core),4)
    def test_exchanges_incomparable(self):
        b=P.bias()["train"];self.assertGreater(b["supports_more_income"],0);self.assertGreater(b["rejects_more_income"],0);self.assertGreater(b["equal_cash"],0)
        v=P.bias()["validation"];self.assertGreater(v["supports_more_income"],0);self.assertGreater(v["rejects_more_income"],0)
    def test_counterfactuals(self):
        e=P.readrows(P.HERE/"core.jsonl")[0];e["arms"][1]["after"]["cash_minor"]-=1
        with self.assertRaisesRegex(ValueError,"cash/event"):P.corechecks(e,P.load((P.HERE/"predictions.json").read_text()))
    def test_semantic_alias(self):
        a=P.tokens("Нужна прежняя смена и помощь соседу");b=P.tokens("Помощь соседу и прежняя смена нужна!")
        self.assertEqual(P.jac(a,b),1.)
    def test_strict_json(self):
        for v in ('{"x":1,"x":2}','NaN'):
            with self.assertRaises(ValueError):P.load(v)
if __name__=="__main__":unittest.main()
