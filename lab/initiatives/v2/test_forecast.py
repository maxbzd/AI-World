"""Small synthetic worlds and exported fixtures; never replay the actual test set here."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from . import experiment as ex
from . import generate
from .infer import FEATURES, SCHEMA, TARGETS, checked, predict
from lab.initiatives import train as v1
import numpy as np


def row(i):
    x = [int(k == i % 4) for k in range(4)] + [0, i % 2, 55 + i % 8, 70, 45, 1,
                                               .7, .6, 4 + i % 7, 5, 15, 1]
    return dict(created=1, field="music", x=x,
                y=dict(published=i % 3 != 0, adopted=i % 3 == 1,
                       stopped=i % 3 == 0, positive_net=False))


class DataTests(unittest.TestCase):
    def test_seed_quarantine_including_empty_worlds(self):
        generate.check_splits(ex.SPLITS)
        used = set()
        for spec in ex.SPLITS.values():
            seeds = generate.seeds(spec)
            self.assertTrue(used.isdisjoint(seeds))
            used.update(seeds)
        self.assertEqual(used, set(range(9010001, 9010257)))
        for seed in (31, 7101, 8101, 9300, 12001, 12016, 9010128):
            parts = copy.deepcopy(ex.SPLITS)
            parts["validation"]["seed"] = seed
            with self.assertRaises(ValueError):
                generate.check_splits(parts)

    def test_wrong_population_replayed_empty_world_and_checksum(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(ex.SPLITS["train"], worlds=8):
            root = Path(tmp)
            path, = generate.paths(root, "train")
            header = dict(ex.STAMP, **ex.SPLITS["train"], schema=v1.VERSION, features=FEATURES)
            worlds = [dict(seed=s, digest=f"{s:016x}", pack=ex.STAMP["pack"], accepted=0,
                           rows=[], until=ex.STAMP["weeks"] * v1.WEEK)
                      for s in generate.seeds(header)]

            def write():
                path.write_text("".join(json.dumps(w) + "\n" for w in [header] + worlds))
                return {path.name: generate.sha(path)}

            seen = set()
            hashes = write()
            self.assertEqual(len(ex.load_split(root, "train", hashes, seen)), 8)
            with self.assertRaisesRegex(ValueError, "repeated"):
                ex.load_split(root, "train", hashes, seen)
            header["people"] = 20
            wrong = write()
            with self.assertRaisesRegex(ValueError, "checksum"):
                ex.load_split(root, "train", hashes, set())
            with self.assertRaisesRegex(ValueError, "cohort"):
                ex.load_split(root, "train", wrong, set())
            header["people"] = 16
            for w in worlds:
                w["seed"] += 1
            header["seed"] += 1
            with self.assertRaisesRegex(ValueError, "range"):
                ex.load_split(root, "train", write(), set())

    def test_one_minute_short_is_never_a_label_even_for_known_outcomes(self):
        for i in (0, 1, 2):
            w = dict(until=26*v1.WEEK + 1, accepted=1, rows=[row(i)])
            v1.validate(w)
            w["until"] -= 1
            with self.assertRaisesRegex(ValueError, "incomplete"):
                v1.validate(w)

    def test_holdout_only_after_selection_and_no_refit(self):
        def sample(name):
            return {s: dict(rows=[row(s), row(s+1)], accepted=2) for s in generate.seeds(ex.SPLITS[name])}

        def once(change_outcomes):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                generate.save(root / "generation.json", dict(shards_sha256={},
                              protocol_sha256=generate.sha(ex.HERE / "protocol.json")))
                opened = []

                def load(d, name, hashes, seen):
                    opened.append(name)
                    data = sample(name)
                    if name in ("test", "transfer"):
                        for file in ("weights", "validation", "fixtures"):
                            self.assertTrue((d / f"{file}.json").exists())
                        if change_outcomes:
                            for w in data.values():
                                for r in w["rows"]:
                                    r["y"] = row(0)["y"]
                                    r["x"][6] = 100.
                    return data

                with patch.object(ex, "load_split", side_effect=load):
                    ex.run(root)
                self.assertEqual(opened, ["train", "validation", "test", "transfer"])
                return [(root / f"{p}.json").read_bytes()
                        for p in ("weights", "validation", "fixtures", "evaluation")]

        first, second = once(False), once(True)
        self.assertEqual(first[:3], second[:3])
        self.assertNotEqual(first[-1], second[-1])


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.train = [row(i) for i in range(96)]
        cls.valid = [row(i) for i in range(96, 116)]
        cls.model, _ = ex.fit(cls.train, cls.valid)

    def test_no_observations_and_single_class(self):
        with self.assertRaisesRegex(ValueError, "empty"):
            ex.fit([], [row(0)])
        with self.assertRaisesRegex(ValueError, "empty"):
            ex.fit([row(0)], [])
        for i, pair in [(0, (0., 0.)), (1, (1., 1.)), (2, (1., 0.))]:
            model, _ = ex.fit([row(i)], [row(3)])
            self.assertEqual(model["conditional"]["constant"], pair[1])
            for method in ex.CANDIDATES:
                self.assertEqual(predict(model, row(3)["x"], method), pair)
        model, _ = ex.fit([row(0), row(1)], [row(2)])
        self.assertEqual(predict(model, row(3)["x"], "track"), (.5, .5))

    def test_scalar_predictions_match_independent_vectorized_implementation(self):
        expected, _ = v1.fit(self.train, self.valid)
        x = v1.features(self.valid)
        for j, key in enumerate(TARGETS):
            for method, vector in v1.predict(expected, x, key).items():
                actual = [predict(self.model, r["x"], method)[j] for r in self.valid]
                np.testing.assert_allclose(vector, actual, atol=1e-12, rtol=0)
        # Conditional training ignores every nonpublication; no observed target at inference.
        published = v1.target(self.train, "published").astype(bool)
        z = v1.transform(v1.features(self.train), self.model)
        fitted = ex.logistic(z[published], v1.target(self.train, "adopted")[published])
        self.assertEqual(self.model["conditional"], fitted)
        vz = v1.transform(x, self.model)
        p = v1.independent(expected, x, "published")["logistic"]
        a = p * v1.sigmoid(vz @ fitted["w"] + fitted["b"])
        actual = [predict(self.model, r["x"], "joint") for r in self.valid]
        np.testing.assert_allclose(actual, np.column_stack([p, a]), atol=1e-12, rtol=0)

    def test_only_x_reaches_predictors(self):
        r = row(0)
        alt = dict(r, created=9999, seed=22, id=4, field="other", users=100, y=row(1)["y"])
        frozen = json.loads(ex.FROZEN.read_text())
        result = ex.forecasts([r, alt], self.model, frozen)
        self.assertEqual(set(result), set(ex.CANDIDATES + ex.PROTOCOL["frozen"]))
        for p in result.values():
            np.testing.assert_array_equal(p[0], p[1])
        for x in (r, r["x"]+[10], r["x"][:-1], [float("nan")] + r["x"][1:]):
            with self.assertRaises(ValueError):
                predict(self.model, x, "track")

    def test_pooling_probability_bounds_and_unseen_direction(self):
        model = copy.deepcopy(self.model)
        model["published"]["track"][0] = .25
        model["adopted"]["track"][0] = .75
        self.assertEqual(predict(model, row(0)["x"], "track"), (.5, .5))
        for pair in ((1, 1.01), (1.01, 0), (0, -.1), (.5, .6), (.9, float("nan"))):
            with self.assertRaises(ValueError):
                checked(*pair)
        self.assertEqual(checked(0, 0), (0, 0))

    def test_invalid_heads_cannot_be_hidden_by_pooling_or_normalization(self):
        model = copy.deepcopy(self.model)
        model["published"]["track"][0] = -.25
        model["adopted"]["track"][0] = 1.25
        with self.assertRaisesRegex(ValueError, "marginal"):
            predict(model, row(0)["x"], "track")
        model["scale"][4] = 0.
        with self.assertRaisesRegex(ValueError, "scale"):
            predict(model, row(0)["x"], "logistic")

    def test_frozen_not_eligible_and_tie_break(self):
        y = np.ones((1, 2))
        scores = {m: y*.5 for m in reversed(ex.CANDIDATES)}
        scores["v1_track"] = y
        self.assertEqual(ex.select(y, scores)[0], "track")

    def test_transfer_cannot_be_ignored_or_reselect_model(self):
        results = {part: {"paired": {"joint_minus_v1_track": {
            "brier": {"mean": {"ci95": [-.02, -.001]}},
            "log_loss": {"mean": {"delta": 0.}}
        }}} for part in ("test", "transfer")}
        self.assertTrue(ex.passes(results, "joint", "v1_track"))
        check = results["transfer"]["paired"]["joint_minus_v1_track"]
        check["brier"]["mean"]["ci95"][1] = 0.
        self.assertFalse(ex.passes(results, "joint", "v1_track"))
        check["brier"]["mean"]["ci95"][1] = -.001
        check["log_loss"]["mean"]["delta"] = .00001
        self.assertFalse(ex.passes(results, "joint", "v1_track"))
        results["transfer"]["paired"] = None
        self.assertFalse(ex.passes(results, "joint", "v1_track"))

    def test_zero_observations_and_last_calibration_bin(self):
        self.assertEqual(ex.summary([], {}), {"n": 0})
        y = np.array([[0, 0], [1, 1]])
        stats = ex.summary(y, {"p": np.ones((2, 2))}, bins=True)["published"]["p"]
        self.assertEqual(stats["bins"], [{"bin": 9, "n": 2, "p": 1., "rate": .5}])
        self.assertEqual(stats["ece"], .5)
        self.assertTrue(np.isfinite(stats["log_loss"]))

    def test_paired_draws_resample_whole_worlds_keep_both_targets_together(self):
        y = np.zeros((3, 2))
        pred = {m: y.copy() for m in ex.CANDIDATES + ex.PROTOCOL["frozen"]}
        pred["network"][:2, 0] = 1
        draws = np.array([[3, 0, 0], [0, 3, 0], [1, 1, 1], [0, 0, 3]])
        result = ex.paired(y, pred, np.array([0, 0, 1]), draws, "network")
        diff = result["network_minus_logistic"]["brier"]
        self.assertAlmostEqual(diff["mean"]["delta"], 1/3)
        np.testing.assert_allclose(diff["mean"]["ci95"], v1.ci([.5, 0., 1/3]))
        self.assertEqual(diff["adopted"]["ci95"], [0., 0.])
        self.assertIsNone(ex.paired(y, pred, np.array([0, 0, 0]), draws, "network"))


class ExportTests(unittest.TestCase):
    def test_published_report_denominators_and_calibration(self):
        report = json.loads((ex.HERE / "evaluation.json").read_text())
        counts = json.loads((ex.HERE / "manifest.json").read_text())["counts"]
        validation = json.loads((ex.HERE / "validation.json").read_text())
        best = validation["selected"]
        for ref, passed in report["passes_vs"].items():
            self.assertEqual(ex.passes(report, best, ref), passed)
        for part in ("test", "transfer"):
            all_rows = report[part]["overall"]
            groups = report[part]["groups"]
            n = all_rows["n"]
            self.assertEqual(n, counts[part]["complete"])
            self.assertEqual(n, sum(groups[k]["n"] for k in FEATURES[:4]))
            self.assertEqual(n, groups["rare"]["n"] + groups["common"]["n"])
            for key in TARGETS:
                self.assertEqual(all_rows[key]["successes"], counts[part][key])
                self.assertAlmostEqual(all_rows[key]["rate"], counts[part][key] / n)
                for method in ex.CANDIDATES + ex.PROTOCOL["frozen"]:
                    rec = all_rows[key][method]
                    bins = rec["bins"]
                    self.assertEqual(sum(b["n"] for b in bins), n)
                    observed = sum(b["n"] * b["rate"] for b in bins)
                    self.assertAlmostEqual(observed, counts[part][key])
                    ece = sum(b["n"] * abs(b["p"] - b["rate"]) for b in bins) / n
                    self.assertAlmostEqual(ece, rec["ece"])
                    p = all_rows["published"][method]["predicted"]
                    a = all_rows["adopted"][method]["predicted"]
                    checked(p, a)

    def test_exported_pairs_and_checksums(self):
        def read(name):
            return json.loads((ex.HERE / name).read_text())

        manifest = read("manifest.json")
        self.assertEqual(generate.sha(ex.HERE / "protocol.json"), manifest["protocol_sha256"])
        # Future merges may change the engine and city packs. Only the full
        # reproduction, not this fixture test, requires the historical checkout.
        for name, digest in manifest["source_sha256"].items():
            if name.startswith("lab/initiatives/v2/"):
                self.assertEqual(generate.sha(Path(name)), digest)
        for name, digest in manifest["result_sha256"].items():
            self.assertEqual(generate.sha(ex.HERE / name), digest)
        model = read("weights.json")
        self.assertEqual(model["schema"], SCHEMA)
        self.assertEqual(model["features"], FEATURES)
        self.assertEqual(model["selected"], read("validation.json")["selected"])
        fixtures = read("fixtures.json")
        self.assertEqual(len(fixtures), 6)
        for case in fixtures:
            for name, pair in case["pairs"].items():
                actual = predict(model, case["x"], name)
                np.testing.assert_allclose(actual, pair, atol=1e-12, rtol=0)
            self.assertEqual(predict(model, case["x"]), predict(model, case["x"], model["selected"]))
