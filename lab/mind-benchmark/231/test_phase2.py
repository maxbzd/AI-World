"""Defensive mutation checks for the read-only recount; no services or saves."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from phase2 import (
    decode, index, miniature, observed_delivery, screen, trial_key, validate_trial,
)


def rows():
    p = {"run_id": "r", "case_id": "c", "method_id": "rules", "repeat": 0,
         "seed": 3, "environment": "lab", "adapter_sha256": None, "actor": "rules",
         "revision": "fixture-v1"}
    q = {k: v for k, v in p.items() if k != "revision"}
    q.update(attempt_id="a1", model_revision="fixture-v1", status="ok",
             output={"intent": "x", "first_step": "y", "rationale": "z", "abstain": False},
             latency_ms=0, fallback_for=None, event_refs=[], cost={"currency": "USD", "minor": 0})
    q["raw_output"] = json.dumps(q["output"])
    c = {"case_id": "c", "family_id": "f", "variant": "A", "language": "ru"}
    return p, q, c


class NegativeControls(unittest.TestCase):
    def test_duplicate_keys_and_nonfinite(self):
        for bad in ('{"x": true, "x": false}', '{"x": NaN}'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                decode(bad)

    def test_conflicting_normalization(self):
        _, q, _ = rows()
        q["raw_output"] = "{}"
        with self.assertRaisesRegex(ValueError, "raw/normalized"):
            validate_trial(q)

    def test_invalid_success(self):
        _, q, _ = rows()
        for invalid in ({"intent": "yes"}, {"intent": " ", "first_step": "y",
                                           "rationale": "z", "abstain": False}):
            q["output"] = invalid
            with self.assertRaisesRegex(ValueError, "invalid normalized success"):
                validate_trial(q)

    def test_invalid_latency_and_spend(self):
        for value in (-1, float("inf"), True):
            _, q, _ = rows()
            q["latency_ms"] = value
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "bad latency"):
                validate_trial(q)
        _, q, _ = rows()
        q["cost"]["minor"] = 1
        with self.assertRaisesRegex(ValueError, "unexpected cost"):
            validate_trial(q)

    def test_duplicate_attempt_id_even_with_unique_pairs(self):
        p, q, c = rows()
        pp, qq = dict(p, repeat=1), dict(q, repeat=1)
        with self.assertRaisesRegex(ValueError, "duplicate attempt id"):
            screen([p, pp], [q, qq], [c], True)

    def test_missing_and_unplanned(self):
        p, q, c = rows()
        for pair in (([p], []), ([], [q])):
            with self.subTest(pair=pair), self.assertRaisesRegex(ValueError, "attempt denominator"):
                screen(*pair, [c], True)

    def test_wrong_model_revision_or_substitution(self):
        p, q, c = rows()
        with self.assertRaisesRegex(ValueError, "trial origin mismatch"):
            screen([p], [dict(q, model_revision="foreign")], [c], True)
        with self.assertRaisesRegex(ValueError, "substitute"):
            screen([p], [dict(q, fallback_for="old-attempt")], [c], True)

    def test_actor_and_actual_completion_are_not_interchangeable(self):
        p, q, c = rows()
        with self.assertRaisesRegex(ValueError, "real-model execution"):
            screen([dict(p, actor="real_model")], [dict(q, actor="real_model")], [c], True)

    def test_blue_fixture_primary_trial(self):
        p, q, c = rows()
        actual = screen([p], [q], [c], True)
        self.assertEqual(actual["statuses"], {"ok": 1})
        self.assertEqual(actual["complete_unblocked_full_weight_pairs"], 0)

    def test_partial_fixture_denominator_is_retained(self):
        p, q, c = rows()
        self.assertEqual(screen([p], [], [c], False)["missing_rows"], 1)
