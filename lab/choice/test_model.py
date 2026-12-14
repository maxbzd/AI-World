"""Регрессии протокола, независимости миров, маски и инференса."""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from experiment import Dataset, evaluate, independent, learning_curves, splits
from model import ACTIONS, FEATURES, GOALS, HERE, PLAN, choose, encode, load_weights, predict


def offer(action):
    return {"action": action, "x": [0.] * 16, "minutes": 60, "price_minor": 0}


def point(person, gain):
    return {
        "resident": person, "start": 0, "at": 10, "end": 1440, "ordinary": "wait",
        "options": [
            {"offer": offer("walk"), "result": {"delta": [gain + .1, -1., 0.], "declined": False}},
            {"offer": {**offer("invite"), "minutes": 10},
             "result": {"delta": [0., 0., 0.], "declined": True}},
        ],
        "excluded": {a: "time" for a in PLAN["actions"] if a not in ("walk", "invite")},
    }


def world(seed, *points):
    return {"seed": seed, "initial": f"abc{seed}", "pack": "pack",
            "people": PLAN["people"], "weeks": PLAN["weeks"], "points": points}


def dataset(*worlds):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "sample.jsonl"
        path.write_text("".join(json.dumps(w) + "\n" for w in worlds), encoding="utf-8")
        return Dataset(path, range(1, len(worlds) + 1))


class ModelTests(unittest.TestCase):
    def test_only_predecision_data(self):
        x = offer("walk")
        for bad in [*({k: 1} for k in ["seed", "id", "result", "future", "score"]),
                    {"price_minor": -1}, {"minutes": 0}, {"minutes": 1441}, {"action": "wait"},
                    {"x": [np.nan] * 16}, {"x": [1.1] * 16}, {"x": ["1"] * 16}, {"x": [0.] * 17}]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                encode([[{**x, **bad}]])
        with self.assertRaises(ValueError):
            encode([[x, x]])

    def test_legal_only_wait_on_ties_and_respect_player(self):
        w = np.zeros((len(FEATURES), len(GOALS)))
        w[FEATURES.index("mentor"), :] = 9.  # нет в меню, несмотря на высокий балл
        w[FEATURES.index("walk"), :] = [.1, .2, 0.]
        offers = [offer("walk"), offer("book")]
        self.assertEqual(choose([w], "skill", offers), "wait")
        self.assertEqual(choose([w], "wellbeing", offers), "walk")
        self.assertEqual(choose([w], "wellbeing", []), "wait")
        self.assertIsNone(choose([w], "wellbeing", offers, player_turn=True))
        self.assertEqual(choose([w], "wellbeing", [dict(offers[0], price_minor=13000)]), "wait")
        w[0, 0] = np.nan
        with self.assertRaises(ValueError):
            choose([w], "skill", offers)

    def test_saved_inference_and_offer_order(self):
        cases = json.loads((HERE / "fixtures.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(cases), 2)
        for key, weights in load_weights(HERE / "weights.json").items():
            for case in cases:
                for offers in [case["offers"], case["offers"][::-1]]:
                    menu = encode([offers])
                    scores = menu.net(predict(weights, menu.x))[0]
                    for action, expected in case["net"][key].items():
                        np.testing.assert_allclose(scores[ACTIONS.index(action)], expected,
                                                   atol=1e-12, rtol=1e-12)
                    self.assertEqual([choose(weights, g, offers) for g in GOALS], case["selected"][key])

    def test_wrong_schema_and_bad_weights(self):
        models = json.loads((HERE / "weights.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "weights.json"
            for patch in [{"features": FEATURES[::-1]}, {"goals": GOALS[::-1]},
                          {"mlp": models["mlp"][:-1]}, {"ridge": [[float("inf")]]}]:
                path.write_text(json.dumps({**models, **patch}), encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_weights(path)

    def test_repeat_training(self):
        rng = np.random.default_rng(110)
        x = rng.uniform(size=(64, len(FEATURES)))
        y = x[:, :3]
        cfg = dict(PLAN["fit"], epochs=4, batch=13)
        first = list(learning_curves(x, y, cfg))
        second = list(learning_curves(x, y, cfg))
        for a, b in zip(first[-1], second[-1], strict=True):
            np.testing.assert_array_equal(a, b)
        self.assertFalse(np.array_equal(first[0][0], first[-1][0]))

    def test_disjoint_worlds_and_no_partial_or_duplicate_groups(self):
        ranges = splits(PLAN["worlds_inclusive"])
        self.assertEqual(sum(map(len, ranges.values())), 80)
        with self.assertRaises(ValueError):
            splits({"train": [1, 5], "validation": [5, 7], "test": [8, 10]})
        single = world(1, point(1, 1))
        a = dataset(single)
        with self.assertRaises(ValueError):
            independent(a, dataset(single))
        with self.assertRaises(ValueError):
            independent(a, dataset(dict(single, initial="different")))
        with self.assertRaises(ValueError):
            dataset(single, single)
        with self.assertRaises(ValueError):
            dataset(world(1, point(1, 1), point(1, 2)))
        with self.assertRaises(ValueError):
            dataset(world(1, dict(point(1, 1), at=1440 - 59)))
        with self.assertRaises(ValueError):
            dataset(world(1, dict(point(1, 1), ordinary="mentor")))

    def test_equal_world_weight_and_exact_random(self):
        data = dataset(world(1, point(1, 1)), world(2, *(point(i, 0) for i in range(1, 4))))
        # Ожидание: потеря 1 в первом мире и 0 во втором, не (1+0+0+0)/4.
        weights = [np.zeros((len(FEATURES), 3))]
        scores = evaluate(data, {"ridge": weights, "mlp": weights})["policies"]
        self.assertEqual(scores["mlp"]["skill"]["regret"][0], .5)
        self.assertEqual(scores["oracle"]["regret"][0], 0.)
        random = scores["random"]["skill"]
        self.assertAlmostEqual(random["declined"][0], 1/3)
        self.assertAlmostEqual(random["other_worse"][0], 1/3)
        self.assertAlmostEqual(random["regret"][0], 1/3 + (10/600)/3)
        self.assertAlmostEqual(random["minutes"], 70/3)


if __name__ == "__main__":
    unittest.main()
