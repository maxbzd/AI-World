import json
import unittest
from collections import Counter
from dataclasses import replace

from audit import audit, sensitivity
from culture import (FORK, POLICIES, Change, Person, Session, Slot, State, World,
                     decide, make_world, run)
from journal import demo, fixture, leisure, project
from measures import adapted, branches, compare, continuation, focal, metrics, sessions
from study import FINAL, PILOT, exact_repeat


PERSON = Person("A", (32, 0, 0, 0, 0, 0), (12, 15, 0, 3), (32,) * 24, 75)
SLOT = Slot("B", 120, 150, 60, (14, 0, 0, 0, 0, 0), True, 255, -10)
SHOW = Session((2, 1), "A", "drawing", "video", "repeat", (1, 1), (1, 1), -10, True, 255)


def trial(slot=SLOT, person=PERSON, seen=(SHOW,), policy="trust", history=None, key=(3, 5)):
    return decide(person, slot, history or {}, key, seen, policy, Change()).session


def logged(world, policy="trust", **kwargs):
    log = []
    run(world, policy, observe=log.append, **kwargs)
    return log


class ChoiceTests(unittest.TestCase):
    def test_signal_and_adaptation_ablations(self):
        for policy in ("likes", "trust_exact"):
            self.assertEqual(trial(policy=policy).form, "video")
        for policy in ("trust", "likes_flex"):
            self.assertEqual(trial(policy=policy).form, "book")
        self.assertIsNone(trial(person=replace(PERSON, trust=(0,) * 24)))
        self.assertIsNone(trial(seen=(replace(SHOW, likes=0),), policy="likes"))

    def test_no_signal_in_control_even_if_delivery_is_supplied(self):
        self.assertIsNone(trial(policy="solo"))

    def test_group_label_is_not_a_reward(self):
        a = trial()
        b = trial(slot=replace(SLOT, place="A"), person=replace(PERSON, home="B"))
        self.assertEqual(a, replace(b, place="B"))

    def test_independent_origins_even_with_a_similar_post(self):
        a = trial(slot=replace(SLOT, outside=40))
        b = trial(slot=replace(SLOT, outside=40), key=(3, 8))
        self.assertEqual((a.kind, b.kind, a.subject), ("start", "start", b.subject))
        self.assertNotEqual(a.root, b.root)
        self.assertIsNone(a.parent)
        self.assertFalse(a.shared)

    def test_ambiguous_source_does_not_silently_become_a_teacher(self):
        rival = replace(SHOW, id=(2, 3), root=(1, 3))
        e = trial(seen=(SHOW, rival))
        self.assertEqual((e.kind, e.root, e.parent), ("unclear", None, None))
        self.assertEqual(trial(seen=(replace(SHOW, root=None),)).kind, "unclear")

    def test_budgets_apply_in_both_models(self):
        for policy in ("trust", "likes"):
            self.assertIsNone(trial(slot=replace(SLOT, minutes=44), policy=policy))
        paid = replace(SHOW, form="course")
        self.assertIsNone(trial(slot=replace(SLOT, cash=149), seen=(paid,), policy="likes"))
        self.assertEqual(trial(seen=(paid,), policy="likes").cost, 150)

    def test_show_is_optional_and_costs_extra(self):
        previous = {(5, "drawing"): replace(trial(), feedback=8)}
        for minutes, willing, expected in [(89, True, False), (90, False, False), (90, True, True)]:
            e = trial(replace(SLOT, minutes=minutes, can_share=willing), history=previous,
                      key=(4, 5), seen=())
            self.assertEqual((e.shared, e.minutes), (expected, 90 if expected else 75))

    def test_bad_experience_can_deter_and_gap_can_end(self):
        history = {(5, "drawing"): trial()}
        self.assertIsNone(trial(replace(SLOT, outside=50), history=history, key=(4, 5)))
        for week, expected in [(9, "repeat"), (10, "revive")]:
            e = trial(replace(SLOT, outside=40), history=history, key=(week, 5))
            self.assertEqual((e.kind, e.parent), (expected, (3, 5)))

    def test_mass_event_does_not_create_a_tradition(self):
        ids = range(1, 25)
        graph = {k: (1,) if k != 1 else () for k in ids}
        world = World(dict.fromkeys(ids, PERSON),
                      {(w, k): SLOT for w in range(3, 25) for k in ids}, graph, graph)
        log = logged(world, start=State(2, {(1, "drawing"): SHOW}, (SHOW,)))
        events = sessions(log)
        self.assertEqual(len(events), 23)
        self.assertEqual({e.kind for e in events}, {"learn"})
        self.assertEqual(continuation(events, SHOW.root), (0, 0))

    def test_stability_needs_two_people_and_three_windows(self):
        def event(week, person):
            return replace(SHOW, id=(week, person))
        first = [event(13, 2), event(17, 2), event(16, 3), event(18, 3)]
        self.assertEqual(continuation(first, SHOW.root), (2, 0))
        self.assertEqual(continuation(first + [event(24, 2)], SHOW.root), (2, 1))
        self.assertEqual(continuation(first + [event(24, 1)], SHOW.root), (2, 0))


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.world = make_world(701)

    def test_pilot_and_final_do_not_overlap(self):
        self.assertFalse(set(PILOT) & set(FINAL))
        self.assertEqual((len(PILOT), len(FINAL)), (12, 128))

    def test_no_data_from_future(self):
        past = {k: v for k, v in self.world.slots.items() if k[0] <= FORK}
        self.assertEqual(logged(self.world, end=FORK),
                         logged(replace(self.world, slots=past), end=FORK))
        with self.assertRaises(ValueError):
            focal(logged(self.world))
        with self.assertRaises(ValueError):
            trial(history={(5, "drawing"): replace(SHOW, id=(4, 5))})

    def test_shuffle_preserves_both_degrees(self):
        a, b = self.world.incoming, self.world.shuffled
        self.assertNotEqual(a, b)
        for graph in (a, b):
            self.assertEqual(Counter(n for peers in graph.values() for n in peers),
                             Counter({who: 5 for who in graph}))
            self.assertTrue(all(len(set(peers) - {k}) == 5 for k, peers in graph.items()))

    def test_order_and_duplicate_edges(self):
        g = {k: (*reversed(v), v[0]) for k, v in reversed(self.world.incoming.items())}
        self.assertEqual(exact_repeat(self.world), logged(replace(self.world, incoming=g)))

    def test_no_free_time(self):
        slots = {k: replace(v, minutes=0) for k, v in self.world.slots.items()}
        for policy in POLICIES:
            log = logged(replace(self.world, slots=slots), policy)
            self.assertEqual(sessions(log), [])
            self.assertIsNone(focal(log[:288]).root)

    def test_empty_group(self):
        slots = {k: replace(v, place="A") for k, v in self.world.slots.items()}
        log = logged(replace(self.world, slots=slots))
        self.assertEqual(metrics(log, focal(log[:288]), 24)["forms_B"], 0)
        self.assertEqual(list(adapted(sessions(log))), [])
        self.assertEqual(logged(World({}, {}, {}, {})), [])

    def test_two_locations_and_no_transmission(self):
        log = logged(self.world, "solo")
        values = metrics(log, focal(log[:288]), 24)
        self.assertEqual((values["learned"], values["carriers"], values["views"]), (0, 0, 0))
        self.assertGreater(values["false_matches"], 0)
        self.assertTrue(any(len({e.place for e in sessions(log) if e.id[1] == k}) == 2
                            for k in self.world.people))

    def test_common_start_and_channel_cuts(self):
        baseline = exact_repeat(self.world)
        for name, focus, log in compare(self.world, "trust"):
            self.assertEqual(log[:288], baseline[:288])
            audit(self.world, log, "trust", branches(self.world, focus).get(name, Change()),
                  cut=name == "cut_all")
            if name == "keep":
                self.assertEqual(log, baseline)
            if name == "closed":
                self.assertFalse(any(e.id[0] > FORK for _, e, _ in adapted(sessions(log))))
            if name == "cut_all":
                self.assertFalse(any(d.seen for d in log[288:]))

    def test_no_focal_origin_cannot_mute_unknown_lines(self):
        state = State(2, {}, (replace(SHOW, root=None),))
        base = logged(self.world, start=state, end=3)
        self.assertTrue(any(d.seen for d in base))
        self.assertEqual(base, logged(self.world, start=state, end=3,
                                      change=Change(mute=frozenset([1]))))

    def test_bad_ledger_is_not_counted(self):
        log = logged(self.world)
        i = next(i for i, d in enumerate(log) if d.session and d.session.kind == "learn")
        d = log[i]
        for fake in (log[i - 1], replace(d, seen=d.seen * 2), replace(d, seen=((25, 3),)),
                     replace(d, session=replace(d.session, root=None))):
            with self.assertRaises(ValueError):
                audit(self.world, log[:i] + [fake] + log[i + 1:], "trust")

    def test_future_or_replayed_demo_rejected(self):
        for sent in [(SHOW, SHOW), (replace(SHOW, id=(3, 1)),)]:
            with self.assertRaises(ValueError):
                logged(self.world, start=State(2, {}, sent))

    def test_larger_world(self):
        w = make_world(702, 120)
        log = logged(w)
        audit(w, log, "trust")
        self.assertEqual(len(log), 120 * 24)


class EvidenceTests(unittest.TestCase):
    def test_post_contact_and_session_are_not_transmission(self):
        result = demo()
        self.assertEqual(result, {"attended": [(3, 1, 9)], "group_pairs": [(2, 1, 2)],
                                  "sessions": [(4, 0, 9, "drawing", "practice", 90)],
                                  "public_posts": [(1, 1, 47, 5000)]})
        self.assertEqual(demo(through=239)["attended"], [])
        self.assertEqual(demo(through=10079)["sessions"], [])
        first = logged(make_world(29002), end=1)[8].session
        self.assertEqual(leisure(first), list(fixture())[-1][1]["actions"][0]["primitive"])

    def test_beautiful_text_cannot_fabricate_attendance_or_a_session(self):
        events = list(fixture())
        rec = events[2][1]["effects"][0][1]["record"]
        rec.update(attended=False, failed=True, note="Встретились и создали традицию!")
        events[-1][1]["actions"][0].update(ok=False, note="Все повторили!")
        result = demo(events=events)
        self.assertEqual((result["attended"], result["sessions"]), ([], []))

    def test_news_threshold_is_not_a_viewer_list(self):
        events = list(fixture())
        post = events[0][1]["actions"][0]["effects"][0][1]
        post.update(likes=99, new_followers=49)
        self.assertFalse(demo(events=events)["public_posts"])
        post.update(new_followers=50)
        self.assertEqual(demo(events=events)["public_posts"], [(1, 1, 47, 99)])

    def test_replay_duplicate_and_conflicting_seq(self):
        rows = [(i, t, p["type"], p.get("id"), json.dumps(p))
                for i, (t, p) in enumerate(fixture(), 1)]
        self.assertEqual(project(list(reversed(rows)) + rows, 10080), demo())
        with self.assertRaises(ValueError):
            project(rows + [(1, *rows[-1][1:])], 10080)

    def test_adaptation_does_not_prove_lasting_causality(self):
        world = make_world(29003)
        source, first, repeat = next(adapted(sessions(logged(world))))
        self.assertEqual([e.id for e in (source, first, repeat)], [(13, 7), (14, 6), (18, 6)])
        changed = {d.id: d.session for d in logged(world, change=Change(block=(source.id, 6)))}
        self.assertIsNone(changed[first.id])
        self.assertEqual((changed[repeat.id].kind, changed[repeat.id].form), ("start", "book"))

    def test_lost_is_not_just_below_threshold(self):
        world = make_world(29002)
        results = {name: metrics(log, f, 24) for name, f, log in compare(world, "trust")}
        self.assertEqual((results["keep"]["stable"], results["keep"]["lost"]), (0, 0))
        self.assertEqual(results["stop"]["lost"], 1)

    def test_third_person_and_counterfactual(self):
        world = make_world(29008)
        actual = {d.id: d.session for d in logged(world)}
        changed = {d.id: d.session for d in logged(world, change=Change(block=((4, 5), 15)))}
        self.assertTrue(actual[7, 15].shared)
        self.assertIsNone(changed[7, 15])
        self.assertEqual((actual[8, 16].subject, changed[8, 16].subject), ("gardening", "music"))
        _, f, log = next(row for row in compare(world, "trust") if row[0] == "stop")
        self.assertEqual(metrics(log, f, 24)["stable"], 1)
        self.assertEqual(sensitivity(world, f, log), {"tested": 3, "distinct": 0, "strong": 0})


if __name__ == "__main__":
    unittest.main()
