"""Regressions for the independent result reader, without a simulator."""
from unittest import TestCase, main

from run import check_baseline, pick_examples


class Traces(TestCase):
    def test_short_outcomes_and_long_decisions_coexist(self):
        # Old tuple unpacking failed on the first nonempty trace.
        steps = [["invite", 10, 1, 0, 0, 3960], ["wake", 12, 2, 90],
                 ["yes", 13, 2, 90, 0, 3960], ["met", 15, 1, 3960]]
        picks = {}
        pick_examples(picks, {"seed": 9, "traces": {"1.1": steps}})
        self.assertEqual(picks, {"met": (9, "1.1", steps)})

    def test_totals_alone_do_not_certify_an_unchanged_journal(self):
        with self.assertRaises(AssertionError):
            check_baseline(dict(seed=50501, state="", log=""))


if __name__ == "__main__":
    main()
