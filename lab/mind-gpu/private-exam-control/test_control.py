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
        self.v = c.Vault(self.root, c.digest(c.canonical(self.m["sources"])))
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

    def prepared(self):
        seal, pairs, _, _ = c.candidates(self.v)
        rows = [dict(case=a, kind=b, against=k, decision="distinct") for a,b,k in sorted(pairs)]
        r = {"seal":seal, "ballots":{who:copy.deepcopy(rows) for who in self.guard["reviewers"]}}
        self.write("reviews.json", r)
        return r

    def frozen(self):
        self.prepared()
        return c.run(self.v,"freeze")["commitment"]

    def grade(self, commit):
        x = dict(commitment=commit, retired=True, released_model=True, model_sha256="3"*64,
                 policy_sha256="4"*64, grades={r["id"]: i<16 for i,r in enumerate(self.cases)})
        self.write("retired.json", x)
        return x

    def test_roundtrip_no_outbound_detail(self):
        token = self.frozen()
        self.assertEqual(len(token), 64)
        self.grade(token)
        self.assertEqual(c.run(self.v,"retired-summary"), {"outcome":"retired","percent_band":[80,90]})
        self.assertEqual(c.run(self.v,"freeze")["commitment"],token)

    def test_duplicate_retirement_change_rejected(self):
        g = self.grade(self.frozen())
        g["grades"][self.cases[0]["id"]] = None
        self.write("retired.json", g)
        self.assertEqual(c.run(self.v,"retired-summary"), {"outcome":"incomplete"})
        g["grades"][self.cases[0]["id"]] = True
        self.write("retired.json", g)
        with self.assertRaises(c.Stop):
            c.run(self.v,"retired-summary")

    def test_small_cohort_or_incomplete_roster(self):
        self.cases.pop()
        self.write("cases.json", self.cases)
        g = self.grade(self.frozen())
        with self.assertRaises(c.Stop):
            c.run(self.v,"retired-summary")
        g["grades"].pop(self.cases[0]["id"])
        self.write("retired.json", g)
        with self.assertRaises(c.Stop):
            c.run(self.v,"retired-summary")

    def test_no_notional_freeze(self):
        self.prepared()
        self.grade("2"*64)
        with self.assertRaises(FileNotFoundError):
            c.run(self.v,"retired-summary")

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
        p = subprocess.run([sys.executable,"-B",c.__file__,"prepare",str(self.root),self.v.approved_sources],
                           capture_output=True, check=False)
        self.assertEqual((p.returncode,p.stdout,p.stderr),(2,b'{"outcome":"blocked"}\n',b""))
        for mode in ("prepare","freeze","retired-summary","invented-mode"):
            self.write("cases.json", b'BROKEN PRIVATE SENTINEL')
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(c.main([mode,str(self.root),self.v.approved_sources]),2)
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
            c.Vault(self.root,self.v.approved_sources)

    def test_invalid_custody(self):
        self.guard["reviewers"][0] = self.guard["custodian"]
        self.write("custody.json",self.guard)
        self.m["custody"] = c.digest(c.canonical(self.guard))
        self.write("inventory.json",self.m)
        with self.assertRaises(c.Stop):
            c.candidates(self.v)


if __name__ == "__main__":
    unittest.main()
