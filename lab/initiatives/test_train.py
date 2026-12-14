"""Fast protocol, leakage and golden prediction checks, with no raw run required."""
import copy
from contextlib import redirect_stdout
from io import StringIO
import json
from math import exp
from pathlib import Path
import tempfile
import unittest

if __package__:
    from . import train as lab
else:
    import train as lab
import numpy as np


def row(i):
    x = [float(i % 4 == k) for k in range(4)] + [0., 1.]
    x.extend([float(i), 60., 75., 2., .4, .5, 20., 2., 12., 1.])
    return dict(created=1, field="writing", x=x,
                y=dict(published=i % 3 != 0, adopted=i % 3 == 1,
                       stopped=i % 3 == 0, positive_net=False))


class ProtocolTests(unittest.TestCase):
    def test_world_split_before_scaling(self):
        worlds = {9101+i: {"rows": [row(i), row(i+1)]} for i in range(20)}
        worlds[9101]["rows"] = []  # a world with no proposals still belongs to a split
        tr, va, te = lab.split(worlds)
        self.assertEqual([len(tr), len(va), len(te)], [14, 3, 3])
        self.assertEqual(tr + va + te, sorted(worlds))
        with self.assertRaisesRegex(ValueError, "pilot"):
            lab.split(list(worlds)[:8])
        for seed in va + te:
            worlds[seed]["rows"][0]["x"][6] = 500.
        fit = lab.rows_for(worlds, tr)
        model, _ = lab.fit(fit, lab.rows_for(worlds, va))
        self.assertEqual(model["mean"][6], np.mean([r["x"][6] for r in fit]))
        self.assertEqual(model["scale"][4], 1.)  # a constant column

    def test_validation_and_weights_are_blind_to_test_outcomes(self):
        worlds = {9101+i: dict(accepted=4, rows=[row(4*i+j) for j in range(4)])
                  for i in range(20)}
        with tempfile.TemporaryDirectory() as d, redirect_stdout(StringIO()):
            dest = Path(d)
            lab.train(worlds, {}, dest)
            before = (dest / "weights.json").read_bytes()
            report = json.loads((dest / "evaluation.json").read_text())
            for r in lab.rows_for(worlds, lab.split(worlds)[2]):
                r["y"] = dict(published=False, adopted=False, stopped=True, positive_net=False)
            lab.train(worlds, {}, dest)
            after = json.loads((dest / "evaluation.json").read_text())
            self.assertEqual(before, (dest / "weights.json").read_bytes())
            self.assertEqual(report["validation"], after["validation"])
            self.assertNotEqual(report["published"]["rate"], after["published"]["rate"])

    def test_constant_decimal_does_not_amplify_rounding_error(self):
        x = np.full((100, 2), .7)
        scaling = lab.normalize(x)
        self.assertEqual(scaling["scale"], [1., 1.])
        np.testing.assert_array_equal(lab.transform(x, scaling), np.zeros_like(x))

    def test_forecast_ordering_pools_only_impossible_pairs(self):
        raw = {"published": {"reg": np.array([.6, .3, .8, 0.])},
               "adopted": {"reg": np.array([.2, .7, .8, 1.])}}
        ordered = lab.ordered(raw)
        np.testing.assert_allclose(ordered["published"]["reg"], [.6, .5, .8, .5])
        np.testing.assert_allclose(ordered["adopted"]["reg"], [.2, .5, .8, .5])
        self.assertEqual(raw["adopted"]["reg"][1], .7)
        with np.errstate(over="raise"):
            np.testing.assert_allclose(lab.sigmoid(np.array([-1000., 0., 1000.])), [0., .5, 1.])

    def test_ids_targets_and_audit_are_not_features(self):
        original = row(0)
        other = copy.deepcopy(original)
        other.update(seed=9200, id=79, created=9999, field="other",
                     users=100, fee_uah=50, stage="published")
        other["y"] = dict(published=True, adopted=True, stopped=False, positive_net=True)
        np.testing.assert_array_equal(lab.features([original]), lab.features([other]))
        self.assertEqual(lab.features([original]).shape, (1, 16))

    def test_incomplete_horizons_and_impossible_outcomes(self):
        w = dict(accepted=2, until=26*lab.WEEK + 1, rows=[row(0), row(1)])
        lab.validate(w)
        for r in w["rows"]:  # stopped, then adopted
            r["created"] += 1
            with self.assertRaisesRegex(ValueError, "incomplete"):
                lab.validate(w)
            r["created"] -= 1
        w["rows"][0]["y"]["adopted"] = True
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            lab.validate(w)

    def test_invalid_clocks_and_features_do_not_pass_as_complete(self):
        w = dict(accepted=1, until=78*lab.WEEK, rows=[row(0)])
        for value in [-1, float("nan"), -float("inf"), True, 3.5]:
            w["rows"][0]["created"] = value
            with self.subTest(created=value), self.assertRaisesRegex(ValueError, "horizon"):
                lab.validate(w)
        w["rows"][0]["created"] = 0
        for col, value in [(10, 2.), (8, float("nan")), (6, None), (15, 13.), (1, 1.)]:
            w["rows"][0] = row(0)
            w["rows"][0]["x"][col] = value
            with self.subTest(col=col), self.assertRaisesRegex(ValueError, "features"):
                lab.validate(w)

    def test_no_overlapping_shards_or_changed_feature_order(self):
        h = dict(schema=lab.VERSION, horizon_weeks=26, features=lab.FEATURES,
                 seed=9101, worlds=1, people=16, weeks=78,
                 engine_fnv1a="a"*16, generator_fnv1a="b"*16)
        w = dict(seed=9101, accepted=1, rows=[row(1)], pack="c"*16, digest="d"*16,
                 until=78*lab.WEEK)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "sample.jsonl"
            path.write_text(json.dumps(h)+"\n"+json.dumps(w)+"\n")
            with self.assertRaisesRegex(ValueError, "duplicate"):
                lab.load([path, path])
            second = Path(d) / "later.jsonl"
            h2, w2 = dict(h, seed=9102), dict(w, seed=9102)
            second.write_text(json.dumps(h2)+"\n"+json.dumps(w2)+"\n")
            with self.assertRaisesRegex(ValueError, "duplicate"):
                lab.load([path, second])  # same world under another seed
            w2["digest"] = "e"*16
            second.write_text(json.dumps(h2)+"\n"+json.dumps(w2)+"\n")
            self.assertEqual(len(lab.load([path, second])[0]), 2)
            h2["engine_fnv1a"] = "f"*16
            second.write_text(json.dumps(h2)+"\n"+json.dumps(w2)+"\n")
            with self.assertRaisesRegex(ValueError, "mixed protocols"):
                lab.load([path, second])
            second.write_text(json.dumps(h2)+"\n")
            with self.assertRaisesRegex(ValueError, "truncated"):
                lab.load([second])
            h["features"] = lab.FEATURES[::-1]
            path.write_text(json.dumps(h)+"\n"+json.dumps(w)+"\n")
            with self.assertRaisesRegex(ValueError, "order"):
                lab.load([path])
            h.update(features=lab.FEATURES, seed=8101)
            path.write_text(json.dumps(h)+"\n"+json.dumps(w)+"\n")
            with self.assertRaisesRegex(ValueError, "seed"):
                lab.load([path])

    def test_rare_definition_frozen_on_train(self):
        common = row(0)
        rare = row(1)
        train = [common]*10 + [rare]*9
        test = [common] + [rare]*50
        self.assertEqual(lab.groups(train, test)["rare"].tolist(), [False]+[True]*50)

    def test_uncertainty_resamples_whole_worlds_not_rows(self):
        y = np.array([1., 1., 0.])
        preds = {k: np.full(3, .5) for k in ("track", "logistic", "network")}
        result = lab.evaluate(y, preds, np.array([0, 0, 1]), np.array([[2, 0], [1, 1], [0, 2]]))
        self.assertEqual(result["rate_ci95"], lab.ci([1., 2/3, 0.]))
        self.assertAlmostEqual(result["network"]["ece10"], 1/6)
        np.testing.assert_allclose(result["network"]["ci95"]["ece10"], lab.ci([.5, 1/6, .5]))
        with self.assertRaisesRegex(ValueError, "two test worlds"):
            lab.evaluate(y, preds, np.array([0, 0, 0]), np.array([[2, 0], [1, 1]]))
        self.assertEqual(result["network_minus_track_ci95"]["brier"], [0., 0.])
        # Only the middle draw contains both groups. It must not be diluted by empty draws.
        g = lab.gap_contrast(y, preds, y == 1, y == 0, np.array([0, 0, 1]),
                             np.array([[2, 0], [1, 1], [0, 2]]))
        self.assertEqual(g["track"]["ci95"], [-1., -1.])


class ExportTests(unittest.TestCase):
    def test_six_fixtures_scalar_and_batch(self):
        root = Path(__file__).parent
        model = json.loads((root / "weights.json").read_text())
        cases = json.loads((root / "fixtures.json").read_text())
        self.assertEqual(model["features"], lab.FEATURES)
        self.assertEqual(len(cases), 6)
        self.assertEqual({c["x"][:4].index(1) for c in cases}, {0, 1, 2, 3})

        def dot(a, b):
            return sum(x*y for x, y in zip(a, b, strict=True))

        def scalar(case, head):
            z = [(x-m)/s for x, m, s in zip(case["x"], model["mean"], model["scale"], strict=True)]
            linear, net = head["logistic"], head["network"]
            h = [max(0, dot(z, w)+b) for w, b in zip(zip(*net["w"]), net["b"], strict=True)]
            return {
                "track": head["track"][case["x"][:4].index(1)],
                "logistic": 1/(1+exp(-dot(z, linear["w"])-linear["b"])),
                "network": 1/(1+exp(-dot(h, net["out"])-net["bias"])),
            }

        batch = {k: lab.predict(model, lab.features(cases), k) for k in lab.TARGETS}
        crossing = False
        for i, case in enumerate(cases):
            raw = {k: scalar(case, model[k]) for k in lab.TARGETS}
            for name, published in raw["published"].items():
                adopted = raw["adopted"][name]
                if adopted > published:
                    crossing = True
                    published = adopted = (published+adopted)/2
                for key, value in (("published", published), ("adopted", adopted)):
                    self.assertAlmostEqual(value, case[key][name], places=10)
                    self.assertAlmostEqual(batch[key][name][i], value, places=10)
        self.assertTrue(crossing, "golden examples should exercise the ordering rule")


if __name__ == "__main__":
    unittest.main()
