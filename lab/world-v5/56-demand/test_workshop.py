"""Artificial adversarial checks. No inference on the game population."""
from dataclasses import replace
from itertools import permutations
import unittest

from artificial import (B, BLOCKED, CREATIVE, EASY, POOL, SOURCE, TARGET, demonstration,
                        measure, rows)
from workshop import (BIND, DAY, METHODS, MODES, SLOT, Bidder, Errands, Mix, Need, Repair,
                      acceptable, assess, choices, play, propose, tender, validate)


class Artificial(unittest.TestCase):
    def test_distinct_real_constraints(self):
        for task in (SOURCE, TARGET, CREATIVE, EASY, BLOCKED,
                     Repair(("A", "AB", "ABCD", "CD")),
                     Errands(((0, 1), (1, 2), (2, 3), (0, 3)), (0, 1, 2, 3)),
                     Mix(((1, "w"),) * 4, ((0, "w"), (2, "x"), (3, "w"), (3, "p")))):
            feasible = [x for x in permutations(range(4)) if acceptable(task, x)]
            result = propose(choices(task), BIND)
            self.assertEqual(result in feasible, bool(feasible))
            for method in METHODS:
                candidate = propose(choices(task), method)
                if -1 not in candidate:
                    self.assertIn(candidate, feasible)
        for plan in ((), (0, 1, 2, 3), (0, 1, 3, 2), (2, 0, 1, 1), (2, 0, 1, 4),
                     (2, False, 1, 3)):
            self.assertFalse(acceptable(TARGET, plan))

    def test_extreme_cases_without_payment(self):
        simple, no_need, price, busy, failed, late, *jobs = rows()
        self.assertEqual([c.state for c in [simple, no_need, price, busy]],
                         ["self_help", "no_request", "buyer_declined", "workers_declined"])
        self.assertTrue(price.willing)
        self.assertFalse(busy.willing)
        self.assertTrue(acceptable(late.signed.need.task, late.delivery))
        self.assertEqual((failed.status, late.status), ("rejected", "too_late"))
        self.assertTrue(all(not r.transfers and r.net < 0 for r in (failed, late)))
        with self.assertRaises(ValueError):
            play(price, 40)
        self.assertEqual(len({x.delivery for x in jobs}), 3)

    def test_balance_and_voluntary_choice(self):
        request = Need("job", 3, 0, TARGET)
        self.assertEqual(tender(request, POOL).chosen, B)
        self.assertNotIn(5, tender(request, POOL).willing)
        self.assertEqual(tender(request, POOL[::-1]).chosen, B)
        for candidate in (replace(B, free_min=64), replace(B, reserve_per_min=999)):
            self.assertIsNone(tender(request, (candidate,)).chosen)
        self.assertIsNone(tender(replace(request, value=B.ask-1), (B,)).chosen)
        self.assertIsNone(tender(replace(request, patience=89), (B,)).chosen)
        for pool in ((B, B), (replace(B, who=3),), (replace(B, ask=-1),)):
            with self.assertRaises(ValueError):
                tender(request, pool)

    def test_positive_dependency_against_withdrawal_and_shortcuts(self):
        a, runs = demonstration()
        via = runs["shown"]
        self.assertLess(via.signed.accepted, a.signed.need.at)
        self.assertLess(a.decision, via.start)
        self.assertFalse(acceptable(TARGET, a.delivery))
        self.assertFalse(acceptable(SOURCE, via.delivery))
        self.assertEqual(via.trials, (a.trials[-1],))
        self.assertEqual(via.net, B.ask - 2 * 120)
        for result in runs.values():
            self.assertEqual(result.signed, via.signed)
            self.assertEqual(result.start, via.start)
            self.assertLessEqual(result.slots, 4)
            self.assertLessEqual(result.decision, result.signed.need.deadline)
        for mode in ("self", "withdrawn", "label", "garbled"):
            self.assertEqual(runs[mode].status, "rejected")
        self.assertEqual(runs["self"].trials, runs["withdrawn"].trials)
        self.assertEqual(runs["builtin"].delivery, via.delivery)
        self.assertEqual(via.worker_min, runs["builtin"].worker_min + SLOT)
        self.assertGreater(runs["builtin"].net, via.net)

    def test_no_new_success_when_worker_already_knows(self):
        a, runs = demonstration()
        b = runs["shown"]
        direct = play(b.signed, b.start, METHODS[::-1])
        self.assertEqual(direct.delivery, b.delivery)
        self.assertGreater(direct.net, b.net)

    def test_same_method_from_another_invoice_is_not_the_source(self):
        a, runs = demonstration()
        source2 = tender(replace(a.signed.need, key="duplicate"), a.signed.pool)
        another = play(source2, a.start, a.ranking)
        self.assertEqual(another.trials, a.trials)
        with self.assertRaises(ValueError):
            validate(runs["shown"], another)

    def test_no_credit_for_early_same_client_or_same_task(self):
        a, runs = demonstration()
        b = runs["shown"]
        for target in (replace(b.signed.need, at=15), replace(b.signed.need, client=1),
                       replace(b.signed.need, key="repair"), replace(b.signed.need, task=SOURCE)):
            with self.assertRaises(ValueError):
                play(tender(target, POOL), b.start, METHODS, "shown", a)
        for fake in (None, replace(a, status="rejected"), replace(a, transfers=()),
                     replace(a, signed=replace(a.signed, chosen=B))):
            with self.assertRaises(ValueError):
                play(b.signed, b.start, METHODS, "shown", fake)
        with self.assertRaises(ValueError):
            play(b.signed, a.decision - 1, METHODS, "shown", a)
        with self.assertRaises(ValueError):
            play(b.signed, b.start, METHODS, "self", a)

    def test_counterfeit_dual_entry_and_paid_plan(self):
        a, runs = demonstration()
        b = runs["shown"]
        forged = (
            replace(b, transfers=()), replace(b, transfers=b.transfers*2),
            replace(b, transfers=b.transfers[::-1]),
            replace(b, transfers=(("courier", 3, -19999), ("courier", 2, 19999))),
            replace(b, transfers=(("repair", 3, -20000), ("courier", 2, 20000))),
            replace(b, transfers=(("courier", 8, -20000), ("courier", 2, 20000))),
            replace(b, trials=()), replace(b, delivery=a.delivery), replace(b, status="rejected"),
            replace(b, signed=replace(b.signed, need=replace(b.signed.need, budget=25001))),
            replace(b, signed=replace(b.signed, chosen=replace(B, ask=18000))),
        )
        for result in forged:
            with self.assertRaises(ValueError):
                validate(result, a)

    def test_no_synthetic_career_on_one_job(self):
        three = rows()[-3:]
        self.assertTrue(assess(three))
        self.assertFalse(assess([]))
        self.assertFalse(assess(three[:1]))
        self.assertFalse(assess(three[:2]))
        for i, change in [(1, dict(client=3)), (2, dict(client=7)), (2, dict(at=13*DAY))]:
            jobs = three.copy()
            updated = tender(replace(three[i].signed.need, **change), POOL)
            jobs[i] = play(updated, updated.accepted)
            self.assertFalse(assess(jobs))
        for i, change in [(1, dict(key="clip2")), (1, dict(at=2*DAY)), (2, dict(at=28*DAY))]:
            jobs = three.copy()
            updated = tender(replace(three[i].signed.need, **change), POOL)
            jobs[i] = play(updated, updated.accepted)
            with self.assertRaises(ValueError):
                assess(jobs)

    def test_profit_is_after_failed_orders_as_well(self):
        # Minimum bids cover materials if paid, not every failed attempt.
        cases = [(0, 3, CREATIVE), (1, 3, BLOCKED), (2, 6, BLOCKED),
                 (3, 6, CREATIVE), (6, 6, BLOCKED), (21, 3, CREATIVE)]
        results = []
        for day, client, task in cases:
            match = tender(Need(str(day), client, day*DAY, task), (Bidder(2, 500, 0),))
            results.append(play(match, match.accepted))
        # The repair task cannot offset the creative worker's income.
        with self.assertRaises(ValueError):
            assess(results)
        for index in (1, 2, 4):
            m = results[index].signed
            record = tender(replace(m.need, task=replace(CREATIVE, clips=((1, ""),)*4)), m.pool)
            results[index] = play(record, record.accepted)
        self.assertTrue(assess([x for x in results if x.status == "paid"]))
        self.assertEqual(sum(x.net for x in results if x.signed.need.key != "6"), 180)
        self.assertTrue(assess([x for x in results if x.signed.need.key != "6"]))
        self.assertLess(sum(x.net for x in results), 0)
        self.assertFalse(assess(results))

    def test_compressed_counter_matches_all_schedules_for_an_unseen_task(self):
        task = Mix(((2, "a"), (2, "b"), (1, "c"), (1, "d")),
                   ((2, "abcd"), (2, "a"), (1, "bc"), (2, "da")))
        solved = frozenset(m for m in METHODS if acceptable(task, propose(choices(task), m)))
        want = measure({solved: 1, frozenset(): 0})
        a, _ = demonstration()
        target = tender(Need("film", 3, 0, task), POOL)
        for mode in MODES:
            proof = None if mode in ("self", "builtin") else a
            runs = [play(target, 140, ranking, mode, proof) for ranking in permutations(METHODS)]
            record = want["modes"][mode]
            self.assertEqual(record["net_minor"], sum(r.net for r in runs))
            self.assertEqual(record["winner_min"], sum(r.worker_min for r in runs))
            self.assertEqual(record["paid"], sum(r.status == "paid" for r in runs))
