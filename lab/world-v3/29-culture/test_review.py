import unittest
from dataclasses import replace

from culture import Change, World, make_world
from measures import Focus, compare
from review import FRESH, classify, embargo, keeper_rows, one_receipt, score
from study import FINAL, PILOT
from test_culture import PERSON, SLOT, logged


class MechanismTests(unittest.TestCase):
    def setUp(self):
        self.w = make_world(29008)
        _, self.f, self.actual = next(row for row in compare(self.w, "trust") if row[0] == "stop")
        self.stop = Change(stop=(self.f.root[1], self.f.subject))

    def test_fresh_split_is_disjoint(self):
        self.assertFalse(set(FRESH) & (set(PILOT) | set(FINAL)))
        self.assertEqual(len(FRESH), 256)

    def test_one_receipt_has_no_effect_on_prior_weeks_or_other_same_week_acts(self):
        for who, ((week, show), windows) in keeper_rows(self.actual, self.f).items():
            alt = one_receipt(self.w, self.actual, self.stop, who, week, show, self.f.subject)
            d = next(d for d in alt if d.id == (week, who))
            self.assertNotIn(show, d.seen)
            if d.session:
                self.assertNotEqual(d.session.subject, self.f.subject)

    def test_channel_embargo_cuts_receipts_but_not_activity(self):
        log = embargo(self.w, self.stop, self.f.subject)
        events = {d.id: d.session for d in log if d.session}
        self.assertTrue(any(e.subject == self.f.subject for e in events.values()))
        self.assertTrue(any(d.seen for d in log))
        self.assertFalse(any(events[src].subject == self.f.subject for d in log for src in d.seen))
        self.assertFalse(any(e.id[0] > 12 and e.id[1] == self.f.root[1] and
                             e.subject == self.f.subject for e in events.values()))

    def test_late_independent_and_other_path_are_separate(self):
        source = logged(make_world(29003), end=13)
        self.assertIsNotNone(next(d.session for d in source if d.id == (13, 7)))
        alt = logged(make_world(29003), change=Change(block=((13, 7), 6)))
        windows = {0: {"book"}, 1: {"book"}}
        self.assertEqual(classify(alt, 6, (2, 9), "music", windows),
                         ("own_start", 18, {0: "no_execution", 1: "same_form"}))
        # Reusing a reference ID is not evidence that a show was followed.
        self.assertEqual(classify(alt, 6, (18, 6), "music", windows)[0], "own_start")
        self.assertEqual(classify(alt, 6, (2, 9), "music", {1: {"practice"}}),
                         ("own_start", 18, {1: "other_form"}))
        via_other = logged(self.w)
        self.assertEqual(classify(via_other, 16, (2, 5), "gardening", {})[:2],
                         ("other_route_same_line", 8))
        self.assertEqual(classify(via_other, 16, (1, 5), "gardening", {})[0],
                         "other_line")

    def test_positive_control_not_a_mathematical_impossibility(self):
        # Hand-constructed executed reference windows with two exposed continuees.
        # Empty alternatives mean two windows missing for each, together all three.
        a = classify([], 1, (2, 5), "gardening", {0: {"video"}, 1: {"video"}})
        b = classify([], 2, (2, 5), "gardening", {1: {"book"}, 2: {"book"}})
        self.assertEqual(a[:2], ("no_trial", None))
        self.assertEqual(score([a[2], b[2]]), (2, 1))
        self.assertEqual(score([a[2], a[2]]), (2, 0))
        self.assertEqual(score([a[2], {1: "other_form", 2: "no_execution"}]), (1, 0))

    def test_positive_world_through_real_decisions_and_paired_interventions(self):
        people = dict.fromkeys((1, 2, 3), PERSON)
        graph = {1: (), 2: (1,), 3: (1,)}
        slots = {(w, k): replace(SLOT, outside=40 if k == 1 else 56, cash=0,
                                 outcome=9, can_share=(w, k) == (2, 1))
                 for w in range(1, 25) for k in people}
        world = World(people, slots, graph, graph)
        focus = Focus((1, 1), "drawing", None)
        _, observed_focus, base = next(x for x in compare(world, "trust") if x[0] == "stop")
        self.assertEqual(focus, observed_focus)
        stop = Change(stop=(1, "drawing"))
        kept = keeper_rows(base, focus)
        self.assertEqual(set(kept), {2, 3})
        profiles = []
        for who, ((week, show), windows) in kept.items():
            self.assertEqual((week, show), (3, (2, 1)))
            alt = one_receipt(world, base, stop, who, week, show, focus.subject)
            route, _, cats = classify(alt, who, focus.root, focus.subject, windows)
            self.assertEqual(route, "no_trial")
            profiles.append(cats)
        self.assertEqual(score(profiles), (2, 1))

    def test_duplicate_and_reference_without_a_teacher_rejected(self):
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError):
            keeper_rows(self.actual * 2, self.f)
        cropped = [d for d in self.actual if not (d.session and d.session.kind == "learn")]
        with self.assertRaises(ValueError):
            keeper_rows(cropped, self.f)
        self.assertEqual(keeper_rows(self.actual, Focus(None, None, None)), {})

    def test_blocking_a_non_source_does_not_pass_as_causal(self):
        with self.assertRaises(ValueError):
            one_receipt(self.w, self.actual, self.stop, 15, 5, (4, 16), self.f.subject)


if __name__ == "__main__":
    unittest.main()
