"""Offline tests: no saved games, no live services, no sealed outcomes required."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import numpy as np

from adviser import (ACTIONS, GOALS, HERE, PLAN, advise, choose, encode, load, read,
                     unpack)
from experiment import checks, decode, decisions, fit
from sample import splits


def fake(context, seed=1):
    options = ["wait", *(item["action"] for item in context["offers"])]
    return dict(input=context, seed=seed, resident=12, start=1000, at=1000,
                outcomes={a: dict(declined=False, alive=[True]*3,
                                  levels=[[10., 20., 30.] for _ in range(3)]) for a in options})


class Advice(unittest.TestCase):
    def setUp(self):
        self.model = load()
        self.fixtures = read(HERE / "fixtures.json")
        self.ctx = self.fixtures[0]["input"]

    def test_reload_predictions_and_order(self):
        for row in self.fixtures:
            ctx = row["input"]
            for goal, expected in zip(GOALS, row["advice"], strict=True):
                self.assertEqual(advise(self.model, ctx, goal), tuple(expected))
                reverse = dict(ctx, offers=ctx["offers"][::-1])
                self.assertEqual(advise(self.model, reverse, goal), tuple(expected))
        self.assertEqual(advise(self.model, self.ctx, "skill"), ("wait", "suggest"))

    def test_noncausal_ids_and_later_events_have_no_input_path(self):
        row = fake(self.ctx)
        changed = fake(self.ctx, seed=100000)
        changed.update(resident=401, world_id="other", journal="later")
        for v in changed["outcomes"].values():
            v["levels"][-1] = [-1e5, 50, 9999]
        a, b = [decisions(decode(r), self.model) for r in (row, changed)]
        np.testing.assert_array_equal(a[0], b[0])
        self.assertEqual(a[1], b[1])
        self.assertEqual(advise(self.model, changed, "skill"), (None, "unfamiliar"))

    def test_unknown_low_support_and_conflict_are_not_pause(self):
        self.assertEqual(advise(self.model, self.ctx, "skill", player_turn=True), (None, "player"))
        self.assertEqual(advise(self.model, self.ctx, "skill", other_goal="contact"),
                         (None, "conflict"))
        self.assertEqual(advise(self.model, self.ctx, "wealth"), (None, "unknown_goal"))
        self.model["n"][:] = 1
        self.assertEqual(advise(self.model, self.ctx, "skill"), (None, "unfamiliar"))

    def test_numeric_ood_and_weak_edge(self):
        for offer in self.ctx["offers"]:
            offer["x"][3] = 1.
        self.assertEqual(advise(self.model, self.ctx, "skill"), (None, "unfamiliar"))
        quiet = self.fixtures[1]["input"]
        self.assertEqual(advise(self.model, quiet, "skill"), (None, "weak_edge"))

    def test_conflicting_predicted_side_effect(self):
        normal, v = encode(self.ctx)
        self.model["bias"][normal, 1] = 10.
        self.assertEqual(choose(self.model, normal, v)[0], (None, "conflict"))

    def test_empty_huge_duplicates_unsupported_and_leaky_fields(self):
        offers = self.ctx["offers"]
        for invalid in ([], offers*100, [offers[0]]*3, [None, None], [1, 2],
                        [dict(offers[0], future=True), *offers[1:]],
                        [dict(offers[0], minutes=-1), *offers[1:]],
                        [dict(offers[0], price_minor=-1), *offers[1:]],
                        [dict(offers[0], x=[float("nan")]*16), *offers[1:]],
                        [dict(offers[0], action="unsupported"), *offers[1:]]):
            self.assertEqual(advise(self.model, dict(self.ctx, offers=invalid), "skill"),
                             (None, "unfamiliar"))

    def test_missing_or_corrupted_weights_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for file in ("weights.json", "seal.json"):
                shutil.copyfile(HERE / file, root / file)
            data = read(root / "weights.json")
            data["bias"][1][2] += .1
            (root / "weights.json").write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "seal"):
                load(root)
            (root / "weights.json").unlink()
            with self.assertRaises(FileNotFoundError):
                load(root)
            data["scale"][0][0] = 0.
            with self.assertRaises(ValueError):
                unpack(data)

    def test_illegal_or_unsupported_best_action_cannot_be_ranked(self):
        unavailable = deepcopy(self.ctx)
        unavailable["offers"] = [o for o in unavailable["offers"] if o["action"] != "invite"]
        self.model["bias"][ACTIONS.index("invite"), 2] = 100.
        self.assertNotEqual(advise(self.model, unavailable, "contact")[0], "invite")
        self.model["n"][ACTIONS.index("invite")] = 0
        self.assertNotEqual(advise(self.model, self.ctx, "contact")[0], "invite")


class Protocol(unittest.TestCase):
    def setUp(self):
        self.ctx = read(HERE / "fixtures.json")[0]["input"]

    def test_closed_world_blocks_are_disjoint(self):
        spec = deepcopy(PLAN["seeds"])
        self.assertEqual([len(v) for v in splits(spec).values()], [64, 24, 48, 24])
        spec["transfer"][0][1] = spec["train"][0][1]
        with self.assertRaisesRegex(ValueError, "Related"):
            splits(spec)

    def test_unequal_forks_malformed_or_lookahead_rows(self):
        row = fake(self.ctx)
        del row["outcomes"]["wait"]
        with self.assertRaises(ValueError):
            decode(row)
        for at in (999, 2439, 2440):
            with self.assertRaises(ValueError):
                decode(dict(fake(self.ctx), at=at))
        row = fake(self.ctx)
        row["outcomes"]["wait"]["declined"] = True
        with self.assertRaises(ValueError):
            decode(row)
        row = fake(self.ctx)
        row["outcomes"]["wait"]["levels"][-1][2] = float("nan")
        with self.assertRaises(ValueError):
            decode(row)

    def test_cost_once_per_horizon_and_pause_zero(self):
        w = decode(fake(self.ctx))
        np.testing.assert_array_equal(w.net[0], np.zeros((3, 3)))
        for offer in self.ctx["offers"]:
            a = ACTIONS.index(offer["action"])
            expected = -(offer["minutes"]/600 + offer["price_minor"]/120000)
            np.testing.assert_allclose(w.net[a], expected)
        np.testing.assert_allclose(w.regret([0]*3), 0)

    def test_learn_shared_only_from_training_rows(self):
        world = decode(fake(self.ctx))
        rows = [world] * 8
        for name in ("mean", "ridge-10"):
            model = unpack(fit(rows, name))
            np.testing.assert_allclose(model["bias"], 0)
            np.testing.assert_allclose(model["coef"], 0)
            self.assertEqual(model["n"][0], 8)

    def test_regression_in_one_size_or_high_concentration_blocks_release(self):
        row = {"coverage": 1., "top": .4, "unique": 4, "cross_harm": [0]*3, "refused": 0.,
               "paired_vs": {k: [[-.3, -.4, -.1] for _ in range(3)]
                             for k in ("ordinary", "hybrid", "wait", "rule")}}
        good = {g: {"long": deepcopy(row), "hybrid": row} for g in GOALS}
        bad = deepcopy(good)
        bad["contact"]["long"]["paired_vs"]["hybrid"][-1][0] = .1
        good["skill"]["long"]["top"] = .99
        result = checks(good, [bad], .5)
        self.assertFalse(result["skill"]["eligible"])
        self.assertFalse(result["contact"]["eligible"])
        self.assertTrue(result["wellbeing"]["eligible"])


if __name__ == "__main__":
    unittest.main()
