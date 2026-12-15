from dataclasses import replace
import unittest

from evidence import Expected, Observed
from experiment import TUNE, count, signature, study, summarize
from ledger import DAY, replay
from practice import (LESSON_COST, ORDER_RESERVE, Method, Worker, distinct_demand,
                      profile, scheduled)
from test_ledger import INITIAL, RAW, observed
from worlds import DAYS, EXIT, STUDENT, TEACHER, Market, Request, run


class PracticeTests(unittest.TestCase):
    def setUp(self):
        self.book = replay(RAW, INITIAL)
        self.proofs = observed(self.book)
        self.h = profile(self.book, self.proofs.paid_work, 6, TUNE, Method(), 3, 32)
        self.worker = Worker(6, "夜の街", TUNE.skills, "freelance", 100)
        self.learner = Worker(7, "夜の街", frozenset({"navigation"}), "part_time", 100)
        self.req = Request(11, TUNE, 130, 150, True, ((3, 1), (1, 2), (1, 3)))

    def test_free_name_invariance_and_collision(self):
        same_job = replace(self.worker, title="Cartógrafa de noches")
        self.assertEqual(same_job.bid(3, 0, self.h), self.worker.bid(3, 0, self.h))
        unknown_job = replace(TUNE, need="other", operations=frozenset({"mend"}),
                              skills=frozenset({"repair"}))
        h = profile(self.book, self.proofs.paid_work, 6, unknown_job, Method(), 3, 32)
        self.assertFalse(h.stable)
        self.assertIsNone(self.worker.bid(3, 0, h))
        self.assertTrue(Method("A").matches(TUNE, unknown_job))  # deliberate false merge

    def test_no_cap_on_new_words_or_results(self):
        new = replace(TUNE, need="नई ज़रूरत", skills=frozenset({"β", "越"}),
                      operations=frozenset({"点", "λ"}), result="Ω")
        self.assertTrue(Method().matches(new, replace(new, audience="ع", result="ψ")))
        self.assertFalse(Method(threshold=7).matches(new, replace(new, audience="ع", result="ψ")))
        with self.assertRaises(ValueError):
            replace(new, skills=frozenset())

    def test_setup_matches_schedule_of_studio_next(self):
        for name, total in {"full_time": 9600, "part_time": 4800, "shifts": 9240,
                            "freelance": 0}.items():
            self.assertEqual(sum(scheduled(name, day) for day in range(28)), total)

    def test_bid_threshold_and_independent_refusal(self):
        self.assertEqual(self.worker.bid(3, 0, self.h), 160)
        h = profile(self.book, self.proofs.paid_work, 6, TUNE, Method("C"), 3, 32)
        self.assertEqual(self.worker.bid(3, 0, h), 100)
        self.assertTrue(self.req.agrees(150, 15000))
        self.assertFalse(self.req.agrees(150, 14999))
        self.assertFalse(self.req.agrees(160, 20000))
        self.assertFalse(replace(self.req, willing=False).agrees(100, 20000))

    def test_invalid_or_missing_rights(self):
        for change in [dict(adult=False), dict(may_work=False)]:
            self.assertIsNone(replace(self.worker, **change).bid(3, 0, self.h))
        self.assertIsNone(self.worker.bid(3, 0, replace(self.h, worker=7)))
        self.assertIsNone(self.worker.bid(3, 0, replace(self.h, work=replace(TUNE, degree=1))))

    def test_same_buyer_and_same_day_cannot_prove_stability(self):
        repeated = [replace(p, contract=replace(p.contract, buyer=1)) for p in self.book.paid]
        self.assertFalse(distinct_demand(repeated, 3))
        self.assertFalse(distinct_demand([replace(p, at=0) for p in self.book.paid], 3))

    def test_fresh_lesson_requires_older_public_source_time_and_consent(self):
        def learn(day=3, busy=0, through=32, access=True, wants=True):
            return self.learner.study(day, busy, self.h, through, access=access, wants=wants)

        for args in [dict(day=2), dict(day=15), dict(busy=720 - LESSON_COST + 1),
                     dict(through=27), dict(access=False), dict(wants=False)]:
            self.assertIsNone(learn(**args))
        self.assertIsNotNone(learn())
        self.assertEqual(self.learner.degree, 0)

    def test_training_is_not_experience_diploma_or_blanket_licence(self):
        lesson = self.learner.study(3, 0, self.h, 32, access=True, wants=True)
        h = profile(self.book, self.proofs.paid_work, 7, TUNE, Method(), 4, 32)
        self.assertFalse(h.stable)
        self.assertIsNone(self.learner.bid(4, 0, h))
        self.assertIsNone(self.learner.bid(3, 0, h, lesson))
        self.assertEqual(self.learner.bid(4, 0, h, lesson), 100)
        for work in (replace(TUNE, degree=1), replace(TUNE, need="something else"),
                     replace(TUNE, operations=frozenset({"brand new"}))):
            self.assertIsNone(self.learner.bid(4, 0, replace(h, work=work), lesson))
        self.assertIsNone(self.learner.bid(4, 0, h, replace(lesson, student=9)))

    def test_two_side_jobs_share_one_clock(self):
        # Tuesday. After 480 scheduled minutes and 60 prior minutes, at most
        # one 136-minute reservation fits. A subsequent request is refused.
        worker = replace(self.worker, id=1, schedule="full_time")
        m = Market(0, Method(), {1: worker})
        m.other[1, 0] = 60
        m.trade(0, self.req, [1])
        self.assertEqual(m.book.used[1, 0], 68)
        m.trade(0, replace(self.req, buyer=12), [1])
        self.assertEqual(len(m.book.paid), 1)
        self.assertEqual(m.decisions[-1]["result"], "no match")
        # A free day permits two, counted exactly once each.
        free = Market(0, Method(), {1: replace(worker, schedule="freelance")})
        free.trade(0, self.req, [1])
        free.trade(0, replace(self.req, buyer=12), [1])
        self.assertEqual(len(free.book.paid), 2)
        self.assertEqual(free.book.used[1, 0], 136)

    def test_failed_order_also_reserves_time_to_cancel(self):
        m = Market(1, Method(), {1: replace(self.worker, id=1)})
        m.other[1, 0] = 720 - 132  # two deliveries fit, their possible cancellation does not
        m.trade(0, self.req, [1])
        self.assertLessEqual(m.busy(1, 0), 720)
        self.assertEqual(m.decisions[-1]["result"], "no match")

    def test_exact_boundary(self):
        busy = 720 - ORDER_RESERVE
        self.assertIsNotNone(self.worker.bid(0, busy, self.h))
        self.assertIsNone(self.worker.bid(0, busy + 1, self.h))
        self.assertIsNone(replace(self.worker, schedule="shifts").bid(0, 0, self.h))

    def test_output_requires_complete_ordered_marks_not_pretty_text(self):
        result, ops = TUNE.result, TUNE.operations
        marks = tuple(sorted(self.req.samples))
        self.assertTrue(self.req.accepts(result, marks, ops))
        for bad in ((), marks[:-1], marks[::-1], marks + (marks[0],)):
            self.assertFalse(self.req.accepts(result, bad, ops))
        self.assertFalse(self.req.accepts(result, marks, frozenset()))
        self.assertFalse(self.req.accepts("Выдающийся результат", marks, ops))


class MarketTests(unittest.TestCase):
    def test_transmission_survives_teacher_departure(self):
        m = run(0, TUNE)
        self.assertEqual(m.lesson.source.sources, (5, 11, 56))
        self.assertEqual(m.teaching_time.total(), LESSON_COST)
        self.assertEqual(count(m, TUNE)["transfer"], 1)
        self.assertTrue(all(p.at < EXIT * DAY for p in m.book.paid if p.contract.worker == TEACHER))
        new = m.history(STUDENT, TUNE, DAYS)
        self.assertTrue(new.stable)
        self.assertTrue(all(p.at >= EXIT * DAY for p in new.records))
        self.assertFalse(m.history(STUDENT, TUNE, DAYS + 14).stable)

    def test_no_transfer_without_access_or_with_private_record(self):
        blocked = run(0, TUNE, access=False)
        self.assertIsNone(blocked.lesson)
        self.assertEqual(count(blocked, TUNE)["transfer"], 0)
        self.assertIsNone(run(0, TUNE, Method("C")).lesson)

    def test_schedule_order_and_rename_invariance(self):
        base = signature(run(0, TUNE))
        self.assertEqual(base, signature(run(0, TUNE, rename=True)))
        self.assertEqual(base, signature(run(0, TUNE, order=(3, 1, 2))))

    def test_can_switch_specialty(self):
        m = run(0, TUNE)
        prior = m.history(TEACHER, TUNE, EXIT)
        self.assertTrue(prior.stable)
        # A second, nonmatching practice in the same ledger is not pooled.
        other = m.evidence.expected[5].work
        history = m.history(TEACHER, other, EXIT)
        self.assertNotEqual(history.sources, prior.sources)
        self.assertFalse(history.stable)
        self.assertEqual(set(history.sources) & set(prior.sources), set())

    def test_actual_switch_without_moving_income(self):
        m = Market(0, Method(), {})
        alternate = replace(TUNE, need="deliver", skills=frozenset({"navigation"}),
                            operations=frozenset({"route", "carry"}), result="receipt")
        for day in (0, 1, 2, 17, 18, 19):
            buyer, work = 11 + day % 3, TUNE if day < 3 else alternate
            deal = len(m.book.deals) + 1
            offered = m.emit(buyer, "offer", day, to=3, brief=work.need, fee=140, days=1)
            samples = ((0, 0),)
            scope = m.evidence.scope
            m.evidence.expect(Expected(scope, deal, offered, buyer, 3, work, samples))
            m.emit(3, "accept", day, deal=deal)
            delivery = m.emit(3, "deliver", day, deal=deal, text=str(deal))
            m.evidence.observe(Observed(scope, deal, 3, delivery, day * DAY, delivery,
                                        work.result, work.operations, samples))
            m.emit(buyer, "pay", day, deal=deal)
        self.assertTrue(m.history(3, TUNE, 3).stable)
        self.assertFalse(m.history(3, alternate, 3).stable)
        self.assertTrue(m.history(3, alternate, 20).stable)
        self.assertFalse(m.history(3, TUNE, 20).stable)
        self.assertEqual(m.book.cash[3], 6 * 140 * 100)

    def test_variants_preserve_qualification(self):
        restricted = replace(TUNE, degree=2)
        m = run(0, restricted)
        self.assertNotIn("target", m.families.values())
        self.assertFalse(m.lesson)
        with self.assertRaises(ValueError):
            replace(TUNE, degree=-1)

    def test_contradicted_proof_counts_as_unknown(self):
        m = run(0, TUNE)
        base = count(m, TUNE)
        m.evidence.observed[4] = replace(m.evidence.observed[4], worker=99)
        self.assertEqual(count(m, TUNE)["unknown"], base["unknown"] + 1)
        self.assertEqual(count(m, TUNE)["income"], base["income"])

    def test_lesson_without_later_demand(self):
        example = run(10, TUNE)
        self.assertTrue(example.lesson)
        self.assertFalse(any(p.at >= EXIT * DAY and example.families[p.deal] == "target"
                             for p in example.book.paid))
        self.assertEqual(count(example, TUNE)["transfer"], 0)

    def test_failed_revision_spends_time_not_money(self):
        m = run(0, TUNE)
        failed = next(d for d in m.decisions if d["result"] == "failed")
        contract = m.book.deals[failed["deal"]]
        self.assertTrue(contract.revised)
        self.assertEqual(contract.minutes, 136)
        self.assertNotIn(failed["deal"], {p.deal for p in m.book.paid})

    def test_false_evidence_not_credited(self):
        m = run(0, TUNE, Method("A"))
        self.assertTrue(m.lesson)
        self.assertEqual(count(m, TUNE)["bad_source"], 1)
        self.assertEqual(count(m, TUNE)["transfer"], 0)

    def test_zero_denominators(self):
        m = Market(1, Method(), {})
        stat = summarize([count(m, TUNE)])
        self.assertIsNone(stat["rates"]["paid/accepted"]["pooled"])
        self.assertEqual(stat["rates"]["income/minutes"]["defined"], 0)

    def test_development_controls_and_sensitivity(self):
        result = study(TUNE, range(4))
        self.assertEqual(result["summary"]["private"]["transfer"], 0)
        self.assertLessEqual(result["summary"]["4days"]["transfer"],
                             result["summary"]["2days"]["transfer"])
