"""Synthetic regression checks and offline validation of the exported run."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from . import data, experiment as ex
from .infer import CANDIDATES, REPRESENTATION, TARGETS, predict, project
from lab.initiatives import train as v1
import numpy as np


def row(i, people=16):
    x = [int(i % 4 == k) for k in range(4)] + [
        0, i % 2, 40 + i % 6, 80, 55, 1, .7, .2, 8 + i % 4, 5, people - 1, 3,
    ]
    return dict(x=x, created=0, field="music", y=dict(published=i % 3 != 0, adopted=i % 3 == 1,
                                                     stopped=False, positive_net=False))


class PopulationDataTests(unittest.TestCase):
    def test_protocol_counts_and_quarantine(self):
        data.validate_cohorts(data.COHORTS)
        seeds = {s for c in data.COHORTS.values() for s in range(c["seed"], c["seed"] + c["worlds"])}
        self.assertEqual(seeds, set(range(9020001, 9020321)))
        for seed in (12016, 9010256, 9020001):
            cohorts = copy.deepcopy(data.COHORTS)
            cohorts["test16"]["seed"] = seed
            with self.assertRaisesRegex(ValueError, "invalid|overlapping"):
                data.validate_cohorts(cohorts)
        missing = {k: c for k, c in data.COHORTS.items() if k != "transfer12"}
        with self.assertRaisesRegex(ValueError, "missing"):
            data.validate_cohorts(missing)

    def test_hash_population_and_duplicate_empty_world(self):
        with tempfile.TemporaryDirectory() as dest, patch.dict(data.COHORTS["transfer12"], worlds=8):
            root = Path(dest)
            seed, path = data.shards(root, "transfer12")[0]
            header = dict(ex.original.STAMP, seed=seed, worlds=8, people=12,
                          schema=v1.VERSION, features=v1.FEATURES)
            worlds = [dict(seed=s, digest=f"{s:016x}", pack=ex.original.STAMP["pack"],
                           until=v1.WEEK*data.PROTOCOL["weeks"], accepted=0, rows=[])
                      for s in range(seed, seed+8)]

            def write():
                path.write_text("".join(json.dumps(r) + "\n" for r in [header] + worlds))
                return {path.name: data.sha(path)}

            seen = set()
            good = write()
            self.assertEqual(len(ex.read_cohort(root, "transfer12", good, seen)), 8)
            with self.assertRaisesRegex(ValueError, "repeated world"):
                ex.read_cohort(root, "transfer12", good, seen)
            header["people"] = 18
            wrong = write()
            with self.assertRaisesRegex(ValueError, "checksum"):
                ex.read_cohort(root, "transfer12", good, set())
            with self.assertRaisesRegex(ValueError, "population"):
                ex.read_cohort(root, "transfer12", wrong, set())

    def test_hash_index_cannot_escape_its_root(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            (path / "pinned").write_text("scheme")
            (path / "inputs").mkdir()
            data.verify_hashes(path, {"pinned": data.sha(path / "pinned")})
            with self.assertRaisesRegex(ValueError, "pinned file"):
                data.verify_hashes(path / "inputs", {"../pinned": data.sha(path / "pinned")})
            with self.assertRaisesRegex(ValueError, "pinned file"):
                data.verify_hashes(path, {"pinned": "0" * 64})

    def test_each_unseen_series_read_only_once_after_selection(self):
        def run(changed):
            with tempfile.TemporaryDirectory() as dest:
                root = Path(dest)
                order = []
                data.save(root / "generation.json", dict(
                    protocol_sha256=data.sha(data.PROTOCOL_PATH), repeated=2,
                    shards_sha256={p.name: "synthetic" for c in data.COHORTS
                                   for _, p in data.shards(root, c)}))

                def read(path, c, hashes, seen):
                    if c in data.HOLDOUT:
                        lock = json.loads((path / "validation.json").read_text())
                        self.assertEqual(lock["weights_sha256"], data.sha(path / "weights.json"))
                        self.assertTrue((path / "fixtures.json").exists())
                    order.append(c)
                    spec = data.COHORTS[c]
                    # Same train and validation bytes regardless of holdout outcomes.
                    return {s: dict(rows=[row(i, spec["people"]) for i in range(start, start+8)], accepted=8)
                            for start, s in enumerate(range(spec["seed"], spec["seed"]+3),
                                                      start=50 if changed and c in data.HOLDOUT else 0)}

                with patch.object(ex, "read_cohort", side_effect=read):
                    ex.run(root)
                self.assertEqual(tuple(order), data.TRAIN + data.VALIDATE + data.HOLDOUT)
                return [(root / n).read_bytes() for n in ex.FILES]

        before, after = run(False), run(True)
        for name, a, b in zip(ex.FILES, before, after, strict=True):
            if name == "evaluation.json":
                self.assertNotEqual(a, b)
            else:
                self.assertEqual(a, b)


class PopulationModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = [row(i, 16) for i in range(80)]
        cls.b = [row(i, 20) for i in range(80, 161)]
        cls.model = ex.fit(cls.a, cls.b)

    def test_matching_share_and_zero_adult_case(self):
        a, b = row(0)["x"], row(0)["x"]
        a[-2:], b[-2:] = [12, 3], [20, 5]
        self.assertEqual(project(a, "share"), project(b, "share"))
        self.assertEqual(predict(self.model, a, "mixed_share"), predict(self.model, b, "mixed_share"))
        self.assertNotEqual(project(a, "raw"), project(b, "raw"))
        b[-2:] = [0, 0]
        self.assertEqual(project(b, "share")[-1], 0.)
        b[-1] = 1
        with self.assertRaisesRegex(ValueError, "proposal"):
            project(b, "share")

    def test_anchor_only_uses_16_person_worlds(self):
        changed = copy.deepcopy(self.b)
        for r in changed:
            r["x"][6] += 20
            r["y"]["adopted"] = False
        model = ex.fit(self.a, changed)
        self.assertEqual(model["models"]["anchor_share"], self.model["models"]["anchor_share"])
        self.assertNotEqual(model["models"]["mixed_share"], self.model["models"]["mixed_share"])

    def test_empty_training_but_not_missing_outcome_stops(self):
        with self.assertRaisesRegex(ValueError, "training cohort"):
            ex.fit([], [row(1, 20)])
        for i, expected in ((0, (0., 0.)), (1, (1., 1.)), (2, (1., 0.))):
            model = ex.fit([row(i, 16)], [row(i, 20)])
            self.assertEqual(predict(model, row(i)["x"]), expected)
            for m in REPRESENTATION:
                self.assertEqual(predict(model, row(i)["x"], m), expected)

    def test_conditional_training_denominator_is_published_train_rows(self):
        model = self.model["models"]["mixed_share"]
        rows = self.a + self.b
        x = np.array([project(r["x"], "share") for r in rows])
        z = v1.transform(x, model)
        publication = v1.target(rows, "published").astype(bool)
        adoption = v1.target(rows, "adopted")
        self.assertEqual(model["adopted_if_published"], ex.original.logistic(z[publication], adoption[publication]))
        self.assertNotEqual(model["adopted_if_published"], ex.original.logistic(z, adoption))

    def test_conditional_is_ordered_and_malformed_heads_fail_closed(self):
        for people in (12, 16, 18, 20):
            for m in REPRESENTATION:
                p, a = predict(self.model, row(0, people)["x"], m)
                self.assertTrue(0 <= a <= p <= 1)
        corrupt = copy.deepcopy(self.model)
        corrupt["models"]["mixed_none"]["published"] = {"constant": 0.}
        corrupt["models"]["mixed_none"]["adopted_if_published"] = {"constant": 1.1}
        with self.assertRaisesRegex(ValueError, "constant"):
            predict(corrupt, row(0)["x"])
        corrupt = copy.deepcopy(self.model)
        corrupt["models"]["mixed_none"]["scale"][-1] = 0.
        with self.assertRaisesRegex(ValueError, "normalization"):
            predict(corrupt, row(0)["x"])

    def test_selection_penalizes_worst_validation_population(self):
        scores = {
            c: {m: dict(brier=.2, log_loss=.4) for m in (*CANDIDATES, "v2_logistic")}
            for c in data.VALIDATE
        }
        self.assertEqual(ex.select(scores), "mixed_none")
        for spec in scores.values():
            spec["v2_logistic"]["brier"] = 0.
            spec["mixed_raw"]["log_loss"] = .8
        scores["validate16"]["mixed_share"]["brier"] = .04
        scores["validate20"]["mixed_share"]["brier"] = .21
        self.assertEqual(ex.select(scores), "mixed_none")
        scores["validate20"]["mixed_share"]["brier"] = .2
        scores["validate20"]["mixed_share"]["log_loss"] = .3
        self.assertEqual(ex.select(scores), "mixed_share")

    def test_cluster_resampling_and_family_bound(self):
        y = np.zeros((3, 2))
        p = {base: y.copy() for base in (*ex.REFERENCE, "mixed_none")}
        p["mixed_none"][:2, 0] = 1.
        draws = np.array([[3, 0, 0], [0, 3, 0], [1, 1, 1], [0, 0, 3]])
        got = ex.contrasts(y, p, np.array([0, 0, 1]), draws, "mixed_none")
        err = got["vs"]["v1_track"]["brier"]["mean"]
        self.assertAlmostEqual(err["delta"], 1/3)
        self.assertEqual(got["draws_nonempty"], 3)
        np.testing.assert_allclose(err["ci95"], np.quantile([.5, 0., 1/3], [.025, .975]))
        self.assertAlmostEqual(err["upper_family95"], np.quantile([.5, 0., 1/3], .9875))
        self.assertIsNone(ex.contrasts(y, p, np.array([0, 0, 0]), draws, "mixed_none"))

    def test_any_failed_cohort_blocks_recommendation(self):
        def one():
            return dict(overall={t: {"mixed_none": {"gap": 0.}} for t in TARGETS},
                        paired={"vs": {"v1_track": {"brier": {"mean": {"upper_family95": -.001}},
                                                      "log_loss": {"mean": {"delta": 0.}}}}})
        parts = {c: one() for c in data.HOLDOUT}
        self.assertTrue(ex.gate(parts, "mixed_none")["recommend"])
        parts["transfer18"]["overall"]["adopted"]["mixed_none"]["gap"] = -.031
        self.assertFalse(ex.gate(parts, "mixed_none")["recommend"])
        parts["transfer18"] = one()
        parts["transfer12"]["paired"]["vs"]["v1_track"]["brier"]["mean"]["upper_family95"] = 0.
        self.assertFalse(ex.gate(parts, "mixed_none")["recommend"])
        parts["transfer12"] = one()
        parts["test16"]["paired"]["vs"]["v1_track"]["log_loss"]["mean"]["delta"] = .001
        self.assertFalse(ex.gate(parts, "mixed_none")["recommend"])


class PopulationExportTests(unittest.TestCase):
    def read(self, name):
        return json.loads((data.HERE / f"{name}.json").read_text())

    def test_provenance_and_exported_predictions(self):
        manifest = self.read("manifest")
        self.assertEqual(manifest["protocol"], data.PROTOCOL)
        self.assertEqual(manifest["protocol_sha256"], data.sha(data.PROTOCOL_PATH))
        self.assertEqual(manifest["baseline_manifest_sha256"], data.sha(data.BASE_MANIFEST_PATH))
        self.assertEqual(manifest["repeated"], 2)
        self.assertEqual(len(manifest["shards_sha256"]), 40)
        self.assertEqual(len(manifest["counts"]), len(data.COHORTS))
        data.verify_hashes(Path.cwd(), manifest["source_sha256"])
        data.verify_hashes(data.HERE, manifest["result_sha256"])
        self.assertEqual(set(manifest["result_sha256"]), set(ex.FILES))
        validation, model = self.read("validation"), self.read("weights")
        self.assertEqual(validation["weights_sha256"], data.sha(data.HERE / "weights.json"))
        self.assertEqual(validation["selected"], ex.select(validation["scores"]))
        self.assertEqual(model["selected"], validation["selected"])
        for example in self.read("fixtures"):
            for method, expected in example["predictions"].items():
                np.testing.assert_allclose(predict(model, example["x"], method), expected, atol=1e-12, rtol=0)

    def test_inference_with_site_disabled(self):
        example = self.read("fixtures")[0]
        command = [sys.executable, "-S", "-m", "lab.initiatives.v2.population.infer", json.dumps(example["x"])]
        p = json.loads(subprocess.check_output(command, text=True))
        np.testing.assert_allclose(list(p.values()), example["predictions"][self.read("weights")["selected"]],
                                   atol=1e-12, rtol=0)

    def test_report_counts_and_recommendation(self):
        counts = self.read("manifest")["counts"]
        report = self.read("evaluation")
        by_cohort = report["cohorts"]
        selected = report["selected"]
        self.assertEqual(report["gate"], ex.gate(by_cohort, selected))
        for name, cohort in by_cohort.items():
            c, overall, groups = counts[name], cohort["overall"], cohort["groups"]
            self.assertEqual(c["accepted"], c["complete"]+c["censored"])
            self.assertEqual(overall["n"], c["complete"])
            self.assertEqual(sum(groups[k]["n"] for k in v1.FEATURES[:4]), overall["n"])
            self.assertEqual(groups["rare"]["n"] + groups["common"]["n"], overall["n"])
            for key in TARGETS:
                self.assertEqual(overall[key]["successes"], c[key])
                self.assertAlmostEqual(overall[key][selected]["gap"],
                                       overall[key][selected]["predicted"] - c[key]/overall["n"])
