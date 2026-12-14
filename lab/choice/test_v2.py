import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from experiment import splits, text_sha256
from experiment_v2 import train_invite
from model import ACTIONS, GOALS, HERE, PLAN
from model_v2 import INVITE, SCHEMA, STRUCT, V2, choose_v2, load_v2, scores, sigmoid, visible


def item(action, minutes, *, price=0, relevant=False):
    return {"action": action, "x": [.90, .85, .99, .01, .03, .5, .5, .5, *([0.] * 8)],
            "minutes": minutes, "price_minor": price,
            "context": {"x": [.42, 0., 1., .5, .5, 0., 0.], "relevant_to_skill": relevant}}


def example_weights():
    h = V2["fit"]["hidden"]
    w = np.zeros((len(SCHEMA), h))
    out = np.zeros((h, len(GOALS)))
    w[SCHEMA.index("party"), 0], out[0, 2] = 1, .95
    # Нейросеть нарочно предсказывает высокий балл приглашению по всем целям.
    w[SCHEMA.index("invite"), 1], out[1, :] = 1, 9.
    return {"mlp": [w, np.zeros(h), out, np.zeros(len(GOALS))],
            "invite": np.array([10., 0., 0., 0., 0.]), "train_acceptance_prior": .65,
            "personalize": False}


class ContextTests(unittest.TestCase):
    def test_small_public_effects_clamp_at_cap_and_floor(self):
        weights = example_weights()
        offers = [item("walk", 60), item("sleep", 480), item("invite", 10)]
        net, p = scores(visible([offers]), weights)
        self.assertAlmostEqual(net[0, ACTIONS.index("walk"), 1], .175)
        self.assertAlmostEqual(net[0, ACTIONS.index("sleep"), 1], -.175)
        self.assertAlmostEqual(net[0, ACTIONS.index("walk"), 2], 1/24 - 60/600)
        self.assertAlmostEqual(net[0, ACTIONS.index("sleep"), 2], -480/600)
        self.assertAlmostEqual(net[0, INVITE, 1], -10/600)
        self.assertAlmostEqual(p[0], .65)

    def test_topic_and_right_to_wait_are_hard_constraints(self):
        weights = example_weights()
        offers = [item("invite", 10), item("party", 240, price=25000)]
        self.assertEqual(choose_v2(weights, "skill", offers), "wait")
        self.assertEqual(choose_v2(weights, "skill", []), "wait")
        self.assertIsNone(choose_v2(weights, "contact", offers, player_turn=True))
        self.assertEqual(choose_v2(weights, "contact", [offers[1]]), "party")
        with self.assertRaises(ValueError):
            visible([[item("invite", 10, relevant=True)]])
        with self.assertRaises(ValueError):
            visible([[item("book", 75)]])

    def test_optional_refusal_penalty_changes_only_contact(self):
        weights = example_weights()
        offers = [item("invite", 10), item("party", 240, price=25000)]
        v = visible([offers])
        default, _ = scores(v, weights)
        guarded, _ = scores(v, weights, guard=STRUCT["guard_refusal_penalty"])
        np.testing.assert_array_equal(default[:, :, :2], guarded[:, :, :2])
        self.assertEqual(choose_v2(weights, "contact", offers), "invite")
        self.assertEqual(choose_v2(weights, "contact", offers, guard=STRUCT["guard_refusal_penalty"]), "party")
        np.testing.assert_array_equal(scores(v, weights, guard=0)[0], default)
        with self.assertRaises(ValueError):
            scores(v, weights, guard=-.1)

    def test_context_schema_refuses_other_peers_hidden_or_future_data(self):
        o = item("invite", 10)
        for k in ("seed", "who", "probability_of_acceptance", "future", "raw_trait", "result"):
            with self.subTest(k=k), self.assertRaises(ValueError):
                visible([[dict(o, context=dict(o["context"], **{k: 1}))]])
        for bad in (None, [0] * 8, [0] * 6 + [float("inf")], [False] * 7):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                visible([[dict(o, context=dict(o["context"], x=bad))]])

    def test_invite_training_is_deterministic_and_not_a_promise(self):
        x = np.array([[1, -.5], [1, -.5], [1, .5], [1, .5]])
        y = np.array([0., 0., 1., 1.])
        a, p = train_invite(x, y)
        b, q = train_invite(x, y)
        np.testing.assert_array_equal(a, b)
        self.assertEqual(p, q)
        prediction = sigmoid(x @ a)
        self.assertTrue(0 < prediction[0] < p < prediction[-1] < 1)

    def test_heldout_domains_and_v1_checkpoint_unchanged(self):
        new, old = splits(V2["worlds_inclusive"]), splits(PLAN["worlds_inclusive"])
        lo, hi = V2["stress"]["seeds"]
        stress = set(range(lo, hi + 1))
        self.assertFalse(stress & set().union(*new.values()))
        self.assertFalse(set(old["test"]) & (set().union(*new.values()) | stress))
        self.assertEqual(text_sha256(HERE / "weights.json"),
                         V2["reference_weights_sha256"])

    def test_checkout_line_endings_do_not_change_reference_hash(self):
        ref = HERE / "weights.json"
        with TemporaryDirectory() as tmp:
            converted = Path(tmp) / "weights.json"
            converted.write_bytes(ref.read_text(encoding="utf-8").replace("\n", "\r\n").encode())
            self.assertEqual(text_sha256(ref), text_sha256(converted))

    def test_saved_inference_and_offers_in_any_order(self):
        weights = load_v2(HERE / "weights_v2.json")
        cases = json.loads((HERE / "fixtures_v2.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(cases), 2)
        for c in cases:
            for offers in (c["offers"], c["offers"][::-1]):
                v = visible([offers])
                net, p = scores(v, weights)
                if c["p_accept"] is not None:
                    self.assertAlmostEqual(c["p_accept"], p[0], places=12)
                for name, expected in c["net"].items():
                    np.testing.assert_allclose(net[0, ACTIONS.index(name)], expected, atol=1e-12, rtol=1e-12)
                self.assertEqual([choose_v2(weights, g, offers) for g in GOALS], c["selected"])
                guarded = [choose_v2(weights, g, offers, guard=STRUCT["guard_refusal_penalty"])
                           for g in GOALS]
                self.assertEqual(guarded, c["guarded"])


if __name__ == "__main__":
    unittest.main()
