from dataclasses import replace
import unittest

from evidence import Evidence, Expected, Observed, RunKey, Verdict
from experiment import TUNE
from ledger import DAY, replay
from practice import Method, Worker
from test_ledger import INITIAL, RAW, observed
from recheck import assess
from worlds import Market, Request, STUDENT, run


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.book = replay(RAW, INITIAL)
        self.ev = observed(self.book)
        self.pay = self.book.paid[0]
        self.receipt = self.ev.observed[17]

    def test_different_world_same_local_ids(self):
        # Local deal/day/delivery numbers alone match in neighbouring forks.
        for scope in (replace(self.ev.scope, seed=27002), replace(self.ev.scope, access=False),
                      replace(self.ev.scope, pricing="floor")):
            foreign = replace(self.receipt, scope=scope)
            with self.assertRaisesRegex(ValueError, "foreign"):
                self.ev.observe(foreign)
            # Defensive validation also covers a loaded sidecar map.
            self.ev.observed[17] = foreign
            self.assertEqual(self.ev.paid_status(self.pay), Verdict.CONFLICT)
            self.assertIsNone(self.ev.paid_work(self.pay))
        self.assertEqual(self.book.cash[6], 155000)

    def test_forged_expectation_or_output_never_backfills_specialty(self):
        old = self.ev.expected[1]
        other_work = replace(TUNE, result="another", operations=frozenset({"repair"}))
        self.ev.observed[17] = replace(self.receipt, result=other_work.result,
                                       operations=other_work.operations)
        self.assertEqual(self.ev.paid_status(self.pay), Verdict.CONFLICT)
        self.ev.observed[17] = self.receipt
        for spec in (replace(old, offered=16), replace(old, buyer=4), replace(old, worker=4),
                     replace(old, scope=replace(self.ev.scope, seed=17))):
            self.ev.expected[1] = spec
            self.assertIsNone(self.ev.paid_work(self.pay))
        self.ev.expected[1] = old
        self.assertEqual(self.ev.paid_work(self.pay), TUNE)

    def test_dropped_reordered_and_duplicate_marks(self):
        for bad in ((), self.receipt.marks[:-1], self.receipt.marks[::-1],
                    ((False, False), (9.0, 1)), ((0,), (9, 1)), [[0, 0], [9, 1]],
                    self.receipt.marks + self.receipt.marks[:1]):
            self.ev.observed[17] = replace(self.receipt, marks=bad)
            self.assertEqual(self.ev.paid_status(self.pay), Verdict.CONFLICT)

    def test_malformed_cursor_cannot_prove_work(self):
        self.ev.observed[17] = replace(self.receipt, after_seq="17")
        self.assertEqual(self.ev.paid_status(self.pay), Verdict.CONFLICT)

    def test_after_pay_can_be_seen_today_not_used_at_settlement(self):
        self.ev.observed[17] = replace(self.receipt, after_seq=19)
        c = self.pay.contract
        self.assertEqual(self.ev.operation(1, c, at=0, through=19), Verdict.WITNESSED)
        self.assertEqual(self.ev.operation(1, c, at=0, through=18), Verdict.UNSEEN)
        self.assertEqual(self.ev.paid_status(self.pay), Verdict.UNSEEN)
        self.ev.observed[17] = replace(self.receipt, at=DAY)
        self.assertEqual(self.ev.operation(1, c, at=DAY, through=19), Verdict.WITNESSED)
        self.assertIsNone(self.ev.paid_work(self.pay))

    def test_same_delivery_claim_twice_does_not_create_confidence(self):
        self.ev.observe(self.receipt)
        self.ev.expect(self.ev.expected[1])
        with self.assertRaisesRegex(ValueError, "conflicting observation"):
            self.ev.observe(replace(self.receipt, result="other"))
        with self.assertRaisesRegex(ValueError, "conflicting expectations"):
            self.ev.expect(replace(self.ev.expected[1], offered=14))
        self.assertEqual(self.ev.observed[17], self.receipt)
        self.assertEqual(self.ev.paid_work(self.pay), TUNE)

    def test_revised_delivery_cannot_reuse_previous_witness(self):
        self.ev.observed[15] = replace(self.receipt, delivery=15, after_seq=15)
        self.ev.observed.pop(17)
        self.assertEqual(self.ev.paid_status(self.pay), Verdict.UNSEEN)

    def test_empty_real_sidecar_keeps_paid_money_unknown(self):
        empty = Evidence(self.ev.scope)
        self.assertEqual([empty.paid_status(p) for p in self.book.paid], [Verdict.UNSEEN] * 3)
        self.assertEqual(self.book.cash[6] - INITIAL[6], 55000)

    def test_witness_accepted_payment_and_profile_are_three_levels(self):
        m = Market(77, Method(), {})
        samples = ((0, 0),)
        scope = m.evidence.scope
        self.assertEqual(m.history(1, TUNE, 1).status, "unsupported")
        for day, buyer in enumerate((11, 11, 12)):
            key = day + 1
            offered = m.emit(buyer, "offer", day, to=1, brief=TUNE.need, fee=130, days=1)
            m.evidence.expect(Expected(scope, key, offered, buyer, 1, TUNE, samples))
            m.emit(1, "accept", day, deal=key)
            delivered = m.emit(1, "deliver", day, deal=key, text="kept out of classifier")
            m.evidence.observe(Observed(scope, key, 1, delivered, day * DAY, delivered,
                                        TUNE.result, TUNE.operations, samples))
            self.assertEqual(m.evidence.operation(key, m.book.deals[key], at=day * DAY,
                                                  through=delivered), Verdict.WITNESSED)
            self.assertEqual(m.book.cash[1], day * 13000)
            self.assertFalse(m.history(1, TUNE, day + 1).stable)
            m.emit(buyer, "pay", day, deal=key)
            self.assertEqual(m.book.cash[1], (day + 1) * 13000)
            self.assertEqual(m.history(1, TUNE, day + 1).status,
                             "recurrent" if day == 2 else "tentative")

    def test_paired_recheck_keeps_smoke_in_tuning_split(self):
        out = assess(TUNE, range(2))
        self.assertEqual(out["audits"]["reproduction"], 12)
        self.assertGreater(out["audits"]["prefix_profiles"], 0)
        self.assertGreater(out["audits"]["accounting_rejections"], 0)
        self.assertEqual(out["matched"]["B–C"]["worlds_rate_defined"], 2)
        self.assertEqual(out["arms"]["B-private"]["trial"].get("transfer", 0), 0)

    def test_flat_quote_neither_waives_certification_nor_consents_for_buyer(self):
        m = run(0, TUNE, pricing="floor")
        self.assertEqual(m.people[STUDENT].degree, 0)
        self.assertTrue(m.lesson)
        h = m.history(STUDENT, TUNE, 28)
        student = Worker(STUDENT, "independent", TUNE.skills, "freelance", 100)
        self.assertEqual(student.bid(28, 0, h, pricing="floor"), 100)
        restricted = replace(h, work=replace(TUNE, degree=1))
        self.assertIsNone(student.bid(28, 0, restricted, pricing="floor"))
        seller = replace(student, id=1, floor=145)
        market = Market(0, Method(), {1: seller}, pricing="floor")
        request = Request(11, TUNE, 130, 140, True, ((0, 0),))
        market.trade(0, request, [1])
        self.assertEqual(market.decisions[0]["result"], "too expensive")
        self.assertEqual(market.book.cash[1], 0)
