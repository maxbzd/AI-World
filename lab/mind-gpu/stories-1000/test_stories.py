import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import corpus as c
import shortcut_audit as sa

class StoryTests(unittest.TestCase):
    def setUp(self):
        self.rows=c.read_stories()
        self.rev=json.loads((c.ROOT/"collision_review.json").read_text(encoding="utf8"))
    def bad(self,fn,reason):
        fn(self.rows)
        with self.assertRaisesRegex(ValueError,reason):
            c.audit(self.rows,self.rev)
    def test_inventory(self):
        m=c.audit(self.rows,self.rev)
        self.assertEqual((m["authored_stories"],m["screened_pairs"],m["coarse_graphs"]),(44,946,40))
        self.assertEqual(set(m["domain_counts"]),c.DOMAINS)
        self.assertEqual(m["masked_policy_counts"],{"ask":30,"check":12,"defer":2})
    def test_duplicate_id(self):
        self.bad(lambda r:r.append(dict(r[0])),"duplicate id")
    def test_declared_translation_origin(self):
        self.bad(lambda r:r.append(dict(r[0],id="retelling")),"duplicate origin")
    def test_non_source_language(self):
        self.bad(lambda r:r[0].update(language="uk"),"translations")
    def test_identical_causal_recipe_with_fresh_ids(self):
        self.bad(lambda r:r[1].update(mechanism=r[0]["mechanism"]),"duplicate mechanism")
    def test_surface_replacement_with_forged_metadata(self):
        def add(rows):
            p=copy.deepcopy(rows[0]);p.update(id="different",origin="another-origin",mechanism="paper>save>gift")
            p["scene"]=p["scene"].replace("водитель","старшая водительница").replace("автобуса","троллейбуса")
            p["branches"]=list(reversed(p["branches"]))
            for b in p["branches"]:
                b["cue"]=b["cue"].replace("ночной","поздний")
            rows.append(p)
        self.bad(add,"possible copied")
    def test_numeric_normalization(self):
        self.assertEqual(c.tokens("Дом №３: 400 коробок"),c.tokens("дом №5: 2 коробок"))
    def test_duplicate_keys(self):
        with self.assertRaisesRegex(ValueError,"duplicate JSON"):
            json.loads('{"id":"x","id":"y"}',object_pairs_hook=c.unique)
    def test_changed_target_requires_new_review(self):
        self.bad(lambda r:next(x for x in r if x["id"]=="boxes").update(intent="Согласовать вид помощи подруге заранее."),"review no longer")
    def test_reject_unknown_class(self):
        self.bad(lambda r:r[2]["graph"].__setitem__(0,"another-new-label"),"unknown graph")
    def test_missing_contrast(self):
        self.bad(lambda r:r[0]["branches"][0].update(action=r[0]["branches"][1]["action"]),"no qualitative contrast")
    def test_mask_cue_leak(self):
        self.bad(lambda r:r[0].update(scene=r[0]["scene"]+" "+r[0]["branches"][0]["cue"]),"exposed")
    def test_mask_action_leak(self):
        self.bad(lambda r:r[0]["missing"].update(action=r[0]["branches"][1]["action"]),"parrots")
    def test_empty_scene(self):
        self.bad(lambda r:r[1].update(scene=" "),"missing scene")
    def test_reject_html_special_data_as_field(self):
        self.bad(lambda r:r[2].update(secret_answer="extra"),"unexpected story fields")
    def test_no_implicit_subjective_label_in_input(self):
        pack=c.read_renderings()
        for s in self.rows:
            a,b,m=list(c.project(s))
            spec=pack[s["id"]]
            for i,row in enumerate((a,b,m)):
                self.assertEqual(row["observation"],c.render(spec,i))
                self.assertNotIn("masked",row["observation"])
            self.assertTrue(all(x not in m["observation"] for x in spec["variants"][:2]))
            self.assertNotEqual(a["target"]["first_step"],b["target"]["first_step"])
            self.assertEqual(m["target"]["abstain"],s["missing"]["kind"]=="defer")
            self.assertFalse(a["target"]["abstain"] or b["target"]["abstain"])
    def test_natural_irrelevant_edit_does_not_change_target_or_permission(self):
        pack=c.read_renderings()
        candidates=[s for s in self.rows if "neutral_alt" in pack[s["id"]]]
        self.assertGreaterEqual(len(candidates),8)
        for s in candidates:
            old=list(c.project(s))[-1]
            new=list(c.project(s,alternate=True))[-1]
            self.assertNotEqual(old.pop("observation"),new.pop("observation"))
            self.assertEqual(old,new)
    def test_equal_length_altered_fact_reverses_action(self):
        expected={"keys":("возврате","полив"),"playlist":("Оставить","Убрать")}
        obs=c.read_renderings()
        for s in self.rows:
            if s["id"] in expected:
                a,b,m=list(c.project(s))
                spec=obs[s["id"]]
                self.assertEqual(*spec["positions"][:2])
                self.assertEqual(len(a["observation"]),len(b["observation"]))
                self.assertIn(expected[s["id"]][0],a["target"]["first_step"])
                self.assertIn(expected[s["id"]][1],b["target"]["first_step"])
                self.assertNotEqual(a["target"]["first_step"],b["target"]["first_step"])
                if s["id"]=="keys":
                    self.assertEqual(spec["positions"],[2,2,2])
                    self.assertEqual(len(m["observation"]),len(a["observation"]))
                    self.assertNotIn(m["target"]["first_step"],[a["target"]["first_step"],b["target"]["first_step"]])
                    self.assertFalse(m["target"]["abstain"])  # ask, not substantive defer
    def test_exact_evidence_in_mask_fails(self):
        spec=c.read_renderings()
        spec["keys"]["variants"][2]=spec["keys"]["variants"][0]+" Ключ всё ещё лежит на столе."
        with self.assertRaisesRegex(ValueError,"sentence exposed"):
            c.audit_renderings(self.rows,spec)
    def test_relay_receipt_and_conditional_cancellation_are_visible(self):
        story=next(x for x in self.rows if x["id"]=="relay")
        a,b,m=list(c.project(story))
        self.assertIn("Сменщик расписался за ночной рейс в графике",a["observation"])
        self.assertIn("При обмене ночной рейс отменят: сменщика нет",b["observation"])
        self.assertNotIn("расписался",m["observation"])
        self.assertNotIn("отменят",m["observation"])
    def test_repeat_last_slot_fails(self):
        spec=c.read_renderings()
        for r in spec.values():
            r["positions"]=[len(r["parts"])]*3
        with self.assertRaisesRegex(ValueError,"fixed sentence placement"):
            c.audit_renderings(self.rows,spec)
    def test_dev_defers_without_relabeling_questions(self):
        data=c.public()
        val=[json.loads(l) for l in data["validation.jsonl"].splitlines()]
        states=[r for r in val if r["target"]["abstain"]]
        self.assertEqual([r["case_id"] for r in states],["s1000-oral-masked-ru"])
        self.assertEqual(sum(r["provenance"]["source_id"]=="narrative-oral" for r in val),3)
        self.assertTrue(any(sa.truth(r) and not r["target"]["abstain"] for r in val))
        train=[json.loads(l) for l in data["train.jsonl"].splitlines()]
        self.assertEqual([r["case_id"] for r in train if r["target"]["abstain"]],["s1000-legend-masked-ru"])
        glossary=next(x for x in train if x["case_id"]=="s1000-glossary-masked-ru")
        self.assertFalse(glossary["target"]["abstain"])
        self.assertIn("вторую сцену",glossary["target"]["first_step"])
        r=next(x for x in self.rows if x["id"]=="oral")
        actions=[x["target"]["first_step"] for x in c.project(r)]
        self.assertIn("две подписанные версии",actions[1])
        self.assertIn("обложку",actions[2])
        self.assertIn("завтра",actions[2])
    def test_empty_resume_cannot_pass_as_defer(self):
        self.bad(lambda r:next(x for x in r if x["id"]=="legend")["missing"]["defer_plan"].update(resume=""),"defer needs distinct")
    def test_missing_interim_cannot_pass_as_defer(self):
        self.bad(lambda r:next(x for x in r if x["id"]=="oral")["missing"]["defer_plan"].pop("interim"),"defer needs distinct")
    def test_defer_plan_is_not_exposed_to_trainer(self):
        for s in self.rows:
            if s["missing"]["kind"]=="defer":
                row=list(c.project(s))[-1]
                self.assertEqual(set(row["target"]),{"intent","first_step","rationale","abstain"})
                self.assertTrue(all(p in row["target"]["first_step"] for p in s["missing"]["defer_plan"].values()))
    def test_unicode_length_no_longer_recovers_labels(self):
        data=c.public()
        ds={s:[json.loads(x) for x in data[s+".jsonl"].splitlines()] for s in sa.SPLITS}
        d=sa.report(ds)
        floor=d["always_evidenced"]
        shape=d["features"]["unicode_chars"]
        for s in sa.SPLITS:
            self.assertLessEqual(shape[s]["correct"],floor[s]["correct"]+2)
            self.assertLess(shape[s]["correct"],shape[s]["total"])
    def test_split_by_story_and_entire_domain(self):
        data=c.public()
        a,b=[[json.loads(l) for l in data[k].splitlines()] for k in ("train.jsonl","validation.jsonl")]
        self.assertEqual((len(a),len(b)),(108,24))
        for field in ("case_id","family_id","scene_or_world_id","observation"):
            self.assertTrue({r[field] for r in a}.isdisjoint(r[field] for r in b))
        for field in ("source_id","translation_group","causal_template"):
            self.assertTrue({r["provenance"][field] for r in a}.isdisjoint(r["provenance"][field] for r in b))
        for s in self.rows:
            rows=list(c.project(s))
            self.assertEqual({r["split"] for r in rows},{"validation" if s["domain"]=="commons" or s["id"] in {"marketday","oral"} else "train"})
    def test_independently_identified_functional_leak_regression(self):
        r={s["id"]:list(c.project(s)) for s in self.rows}
        both=r["bookcart"]+r["marketday"]
        self.assertEqual({x["family_id"] for x in both},{"s1000-audience-flow-vs-offer"})
        self.assertEqual({x["split"] for x in both},{"validation"})
        self.assertEqual(len({x["provenance"]["source_id"] for x in both}),2)
        self.assertFalse(any(x["family_id"]=="s1000-audience-flow-vs-offer"
                             for values in r.values() for x in values if x["split"]=="train"))
    def test_export_cli_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/"batch"
            run=[sys.executable,"-B",str(c.ROOT/"corpus.py"),"export",str(out)]
            subprocess.run(run,check=True,capture_output=True)
            ref={n:(out/n).read_bytes() for n in ("train.jsonl","validation.jsonl","manifest.json")}
            self.assertNotEqual(subprocess.run(run,capture_output=True).returncode,0)
            self.assertEqual(ref,c.public())
            self.assertEqual(ref,{n:(out/n).read_bytes() for n in ref})
    def test_order_independent(self):
        a=c.build(self.rows,self.rev);b=c.build(self.rows[::-1],self.rev)
        self.assertEqual(a,b)
    def test_committed_manifest(self):
        self.assertEqual(c.public()["manifest.json"],(c.ROOT/"manifest.json").read_bytes())

if __name__=="__main__":
    unittest.main()
