"""PUBLIC SENTINELS ONLY. No test prompts, answer keys, translations or holdouts."""
import copy
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import control as c


def tag(n):
    # Alphabetic sentinels: no question or solution is authored here.
    return chr(97 + n // 26) + chr(97 + n % 26)


class Controls(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.write("nonce.bin", bytes(range(32)))  # Public sentinel. Never use in a real vault.
        self.guard = {"checks": dict.fromkeys(c.CHECKS, True), "evidence": "1"*64,
                      "reviewers": ["reader-a", "reader-b"], "custodian": "custodian-c"}
        self.write("custody.json", self.guard)
        self.m = dict(policy=c.POLICY, custody=c.digest(c.canonical(self.guard)),
                      inventory_complete=True, catalogs={}, sources=[])
        pins = {}
        for n, role in enumerate(sorted(c.REQUIRED)):
            # Match the real #210 selectors and use the real validation path, but sentinel blobs.
            family = "public"+tag(n)
            source = {"family_id":family, "observation":"marker "+family+" from inventory"}
            filename = role+".jsonl"
            raw = c.canonical(source)+b"\n"
            self.write(filename, raw)
            s = dict(file=filename, role=role, revision=tag(n)[1]*40 if n < 6 else "0"*40,
                     sha256=c.digest(raw), count=1, family_path="family_id", text_path="observation")
            if role in c.PINS:
                pins[role] = (s["revision"], s["sha256"])
            self.m["sources"].append(s)
            self.m["catalogs"][filename+":"+family] = self.tax(family)
        self.write("inventory.json", self.m)
        self.plan = dict(policy_sha256="4"*64, selection_rule_sha256="5"*64)
        self.write("evaluation-plan.json", self.plan)
        self.plan_pin = self.pin(self.plan)
        self.v = c.Vault(self.root, self.pin(self.m["sources"]), self.plan_pin)
        self.pinpatch = patch.object(c, "PINS", pins)
        self.pinpatch.start()
        self.addCleanup(self.pinpatch.stop)
        self.cases = []
        for i in range(20):
            t = tag(i)
            self.cases.append(dict(id=t, taxonomy=self.tax(t), ru="sentinel "+t+" roman",
                                uk="placeholder "+t+" alternate", rubric_ru="sentinel r",
                                rubric_uk="sentinel u"))
        self.write("cases.json", self.cases)

    def tax(self, v):
        return {k: k+v for k in c.DIM.split()}

    def write(self, name, value):
        p = self.root / name
        p.write_bytes(value if isinstance(value, bytes) else c.canonical(value))
        p.chmod(0o600)

    @staticmethod
    def pin(value):
        return c.digest(c.canonical(value))

    def prepared(self):
        seal, pairs, _, _, _ = c.candidates(self.v)
        rows = [dict(case=a, kind=b, against=k, decision="distinct") for a,b,k in sorted(pairs)]
        r = {"seal":seal, "ballots":{who:copy.deepcopy(rows) for who in self.guard["reviewers"]}}
        self.write("reviews.json", r)
        return r

    def frozen(self):
        self.prepared()
        return c.run(self.v,"freeze")["commitment"]

    def selection(self, commit):
        obj = dict(commitment=commit, plan_sha256=self.plan_pin, **self.plan,
                   model_sha256="3"*64, selection_evidence_sha256="6"*64)
        self.write("selection.json", obj)
        return obj

    def grade(self, selection):
        provenance = {k:v for k,v in selection.items() if k != "selection_evidence_sha256"}
        x = dict(**provenance, retired=True, selection_sha256=self.pin(selection),
                 grading_evidence_sha256="7"*64,
                 grades={r["id"]: i<16 for i,r in enumerate(self.cases)})
        self.write("retired.json", x)
        return x

    def registered(self):
        obj = self.selection(self.frozen())
        self.assertEqual(c.run(self.v, "register-selection", self.pin(obj)),
                         {"outcome":"selection-registered"})
        return obj

    def summary(self, selection, approved_grades):
        return c.run(self.v, "retired-summary", self.pin(selection), self.pin(approved_grades))

    def test_roundtrip_no_outbound_detail(self):
        obj = self.registered()
        grades = self.grade(obj)
        self.assertEqual(self.summary(obj, grades), {"outcome":"retired","percent_band":[80,90]})
        self.assertEqual(c.run(self.v,"freeze")["commitment"],obj["commitment"])
        self.assertEqual(self.summary(obj, grades), {"outcome":"retired","percent_band":[80,90]})

    def test_duplicate_retirement_change_rejected(self):
        obj = self.registered()
        g = self.grade(obj)
        g["grades"][self.cases[0]["id"]] = None
        self.write("retired.json", g)
        self.assertEqual(self.summary(obj, g), {"outcome":"incomplete"})
        g["grades"][self.cases[0]["id"]] = True
        self.write("retired.json", g)
        with self.assertRaises(c.Stop):
            self.summary(obj, g)  # Even a new valid independent digest cannot rewrite this release.

    def test_small_cohort_or_incomplete_roster(self):
        self.cases.pop()
        self.write("cases.json", self.cases)
        obj = self.registered()
        g = self.grade(obj)
        with self.assertRaises(c.Stop):
            self.summary(obj, g)
        g["grades"].pop(self.cases[0]["id"])
        self.write("retired.json", g)
        with self.assertRaises(c.Stop):
            self.summary(obj, g)

    def test_no_notional_freeze(self):
        self.prepared()
        obj = self.selection("2"*64)
        with self.assertRaises(FileNotFoundError):
            c.run(self.v, "register-selection", self.pin(obj))

    def test_no_summary_without_previously_registered_choice(self):
        obj = self.selection(self.frozen())
        g = self.grade(obj)
        with self.assertRaises(FileNotFoundError):
            self.summary(obj, g)

    def test_policy_and_selection_rule_bound_at_freeze(self):
        original = copy.deepcopy(self.plan)
        self.frozen()
        for field in original:
            plan = dict(original, **{field:"8"*64})
            self.write("evaluation-plan.json", plan)
            with self.assertRaises(c.Stop):
                c.run(self.v,"freeze")  # No with-file/self-provided approvals.
            new = c.Vault(self.root, self.v.approved_sources, self.pin(plan))
            with self.assertRaises(c.Stop):
                c.run(new,"freeze")  # Even a newly witnessed plan needs new ballots and freeze.
            old, self.v = self.v, new
            self.prepared()
            with self.assertRaises(c.Stop):
                c.run(new,"freeze")  # New matching ballots cannot rewrite an issued commitment.
            self.v = old

    def test_unpinned_model_or_selection_record_mutations_rejected(self):
        selected = self.registered()
        old_pin = self.pin(selected)
        for field in ("model_sha256", "selection_evidence_sha256"):
            tampered = dict(selected, **{field:"8"*64})
            self.write("selection.json", tampered)
            g = self.grade(tampered)
            with self.assertRaises(c.Stop):
                c.run(self.v, "retired-summary", old_pin, self.pin(g))
            with self.assertRaises(c.Stop):
                c.run(self.v, "register-selection", self.pin(tampered))
            with self.assertRaises(c.Stop):
                self.summary(tampered, g)  # Exact new pin does not replace the earlier selection lock.
        self.write("selection.json", selected)
        self.assertEqual(c.run(self.v,"register-selection",old_pin),
                         {"outcome":"selection-registered"})

    def test_choice_provenance_checked_even_with_matching_independent_pin(self):
        selected = self.selection(self.frozen())
        for field in ("commitment","plan_sha256","policy_sha256","selection_rule_sha256"):
            wrong = dict(selected, **{field:"8"*64})
            self.write("selection.json", wrong)
            with self.assertRaises(c.Stop):
                c.run(self.v, "register-selection", self.pin(wrong))
        self.assertFalse((self.root/"selection.lock").exists())

    def test_grade_provenance_checked_even_with_matching_independent_pin(self):
        selected = self.registered()
        good = self.grade(selected)
        for field in ("commitment","selection_sha256","plan_sha256","model_sha256",
                      "policy_sha256","selection_rule_sha256"):
            wrong = dict(good, **{field:"8"*64})
            self.write("retired.json", wrong)
            with self.assertRaises(c.Stop):
                self.summary(selected, wrong)
        self.assertFalse((self.root/"retirement.lock").exists())

    def test_faked_pass_with_exact_provenance_rejected(self):
        selected = self.registered()
        good = self.grade(selected)
        tampered = dict(good, grades=dict.fromkeys(good["grades"], True))
        self.write("retired.json", tampered)
        with self.assertRaises(c.Stop):
            self.summary(selected, good)
        self.assertFalse((self.root/"retirement.lock").exists())
        self.write("retired.json", good)
        self.assertEqual(self.summary(selected, good), {"outcome":"retired","percent_band":[80,90]})

    def test_review_requires_full_pair_matrix_and_both_readers(self):
        for mutate in (
            lambda r:r["ballots"].pop("reader-b"),
            lambda r:r["ballots"]["reader-b"].pop(),
            lambda r:r["ballots"]["reader-b"].append(r["ballots"]["reader-b"][0]),
            lambda r:r["ballots"]["reader-b"][0].update(decision="uncertain"),
        ):
            r = self.prepared()
            mutate(r)
            self.write("reviews.json", r)
            with self.assertRaises(c.Stop):
                c.run(self.v,"freeze")

    def test_review_invalid_after_rubric_edit(self):
        self.prepared()
        self.cases[0]["rubric_uk"] += " modified"
        self.write("cases.json", self.cases)
        with self.assertRaises(c.Stop):
            c.run(self.v,"freeze")

    def test_old_freeze_blocks_overwrite(self):
        self.frozen()
        self.cases[0]["rubric_uk"] += " modified"
        self.write("cases.json", self.cases)
        self.prepared()
        with self.assertRaises(c.Stop):
            c.run(self.v,"freeze")

    def test_reject_shared_taxonomy_or_function_with_new_names(self):
        original = copy.deepcopy(self.cases)
        for fields in (["family"], c.DIM.split()[1:]):
            self.cases = copy.deepcopy(original)
            other = next(iter(self.m["catalogs"].values()))
            for k in fields:
                self.cases[0]["taxonomy"][k] = other[k]
            self.write("cases.json", self.cases)
            with self.assertRaises(c.Stop):
                c.candidates(self.v)

    def test_private_twins_and_lexical_twins(self):
        original = copy.deepcopy(self.cases)
        for case in (dict(taxonomy=self.cases[1]["taxonomy"]),dict(uk=self.cases[1]["uk"]),
                     dict(ru="MARKER PUBLICAA FROM INVENTORY!!!")):
            self.cases = copy.deepcopy(original)
            self.cases[0].update(case)
            self.write("cases.json", self.cases)
            with self.assertRaises(c.Stop):
                c.candidates(self.v)
        self.assertTrue(c.similar(c.features("A blue sign on route 42 before noon please"),
                                  c.features("A blue sign on route 98 before noon please again")))

    def test_missing_or_stale_source(self):
        orig = copy.deepcopy(self.m)
        for mutate in (lambda m:m["sources"].pop(),
                       lambda m:m["sources"][0].update(count=100),
                       lambda m:m["sources"][0].update(sha256="0"*64),
                       lambda m:m["catalogs"].pop(next(iter(m["catalogs"]))),
                       lambda m:m["catalogs"].update(unused=self.tax("missing")),
                       lambda m:m["sources"][0].update(file="../oops")):
            m = copy.deepcopy(orig)
            mutate(m)
            self.write("inventory.json", m)
            with self.assertRaises((c.Stop, KeyError)):
                c.candidates(self.v)

    def test_separately_pinned_inventory_rejects_relabelled_source(self):
        self.m["sources"][-1]["revision"] = "3"*40
        self.write("inventory.json", self.m)
        with self.assertRaises(c.Stop):
            c.candidates(self.v)

    def test_real_cli_refuses_fixture_and_does_not_echo(self):
        # Standalone subprocess has the actual #210 pins. There is no fixture flag or env bypass.
        p = subprocess.run([sys.executable,"-B",c.__file__,"prepare",str(self.root),self.v.approved_sources,self.plan_pin],
                           capture_output=True, check=False)
        self.assertEqual((p.returncode,p.stdout,p.stderr),(2,b'{"outcome":"blocked"}\n',b""))
        for mode in ("prepare","freeze","retired-summary","invented-mode"):
            self.write("cases.json", b'BROKEN PRIVATE SENTINEL')
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(c.main([mode,str(self.root),self.v.approved_sources,self.plan_pin]),2)
            self.assertEqual(out.getvalue(),'{"outcome":"blocked"}\n')

    def test_cli_complete_correctly_pinned_flow(self):
        base = [str(self.root), self.v.approved_sources, self.plan_pin]

        def invoke(mode, *pins):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(c.main([mode,*base,*pins]),0)
            return json.loads(out.getvalue())

        self.prepared()
        self.assertEqual(set(invoke("prepare")),{"private_review_binding"})
        freeze = invoke("freeze")
        self.assertEqual(freeze["version"],2)
        obj = self.selection(freeze["commitment"])
        chosen = self.pin(obj)
        self.assertEqual(invoke("register-selection", chosen), {"outcome":"selection-registered"})
        g = self.grade(obj)
        self.assertEqual(invoke("retired-summary",chosen,self.pin(g)),
                         {"outcome":"retired","percent_band":[80,90]})

    def test_cli_does_not_accept_missing_independent_pins(self):
        base = [str(self.root), self.v.approved_sources]
        for args in (["freeze",*base], ["register-selection",*base,self.plan_pin],
                     ["retired-summary",*base,self.plan_pin,"8"*64]):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(c.main(args),2)
            self.assertEqual(out.getvalue(),'{"outcome":"blocked"}\n')

    def test_storage_paths_permissions_and_duplicate_json(self):
        f = self.root/"cases.json"
        f.chmod(0o644)
        with self.assertRaises(c.Stop):
            c.candidates(self.v)
        f.chmod(0o600)
        dest = self.root/"other"
        f.rename(dest)
        f.symlink_to(dest)
        with self.assertRaises(OSError):
            c.candidates(self.v)
        f.unlink()
        os.link(dest,f)
        with self.assertRaises(c.Stop):
            c.candidates(self.v)
        with self.assertRaises(c.Stop):
            c.parse(b'{"a":1,"a":2}')
        (self.root/".git").mkdir()
        with self.assertRaises(c.Stop):
            c.Vault(self.root,self.v.approved_sources,self.plan_pin)

    def test_invalid_custody(self):
        self.guard["reviewers"][0] = self.guard["custodian"]
        self.write("custody.json",self.guard)
        self.m["custody"] = c.digest(c.canonical(self.guard))
        self.write("inventory.json",self.m)
        with self.assertRaises(c.Stop):
            c.candidates(self.v)


if __name__ == "__main__":
    unittest.main()
