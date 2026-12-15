"""Adversarial replays of events emitted by the actual judge (probe.rs)."""
import copy
import json
from dataclasses import replace
import unittest

from evidence import Evidence, Expected, Observed, RunKey
from experiment import HERE, TUNE
from ledger import DAY, Book, replay
from practice import Method, profile


RAW = [json.loads(line) for line in (HERE / "core.jsonl").read_bytes().splitlines()]
INITIAL = dict.fromkeys([1, 2, 3, 4, 6], 100_000)


def accepted(entry):
    return entry["event"]["actions"][0]


def observed(book):
    # Separate counterfactual sensor, never claimed to come from the judge.
    ev = Evidence(RunKey(27001, TUNE, Method(), True, "history"))
    for p in book.paid:
        d = p.contract
        samples = ((0, 0), (9, 1))
        ev.expect(Expected(ev.scope, p.deal, d.offered, d.buyer, d.worker, TUNE, samples))
        ev.observe(Observed(ev.scope, p.deal, d.worker, d.delivery, d.delivered_at,
                           d.delivery, TUNE.result, TUNE.operations, samples))
    return ev


class JournalTests(unittest.TestCase):
    def test_actual_core_money_and_time(self):
        book = replay(RAW, INITIAL)
        self.assertEqual([p.seq for p in book.paid], [18, 23, 28])
        self.assertEqual([p.contract.fee for p in book.paid], [250, 150, 150])
        self.assertEqual(book.cash, {1: 75000, 2: 85000, 3: 85000, 4: 100000, 6: 155000})
        self.assertEqual(book.used[6, 0], 4 + 64 + 64)
        self.assertEqual(book.deals[4].phase, "cancelled")
        self.assertEqual(book.used[6, 3], 8)

    def test_real_freelance_practice_is_not_extra_minutes_or_an_extra_payment(self):
        sessions = [(r["seq"], e["record"]["entry"]) for r in RAW
                    for who, e in accepted(r)["effects"] if who == 6 and e["type"] == "life"
                    and e["record"]["change"] == "session"]
        self.assertEqual([i for i, entry in sessions], [15, 17, 22, 27])
        self.assertTrue(all(e["subject"] == "music" and e["minutes"] == 60
                            and e["activity"] == "work" for _, e in sessions))
        self.assertEqual(len(replay(RAW, INITIAL).paid), 3)

    def test_retry_and_reverse(self):
        once = replay(RAW, INITIAL)
        twice = replay(RAW[::-1] + RAW, INITIAL)
        self.assertEqual((twice.cash, twice.paid, twice.used), (once.cash, once.paid, once.used))

    def test_conflicting_id(self):
        collision = copy.deepcopy(RAW[7])
        accepted(collision)["ok"] = False
        with self.assertRaisesRegex(ValueError, "conflicting"):
            replay(RAW + [collision], INITIAL)

    def test_duplicate_as_new_id(self):
        bogus = dict(RAW[7], seq=33)
        with self.assertRaisesRegex(ValueError, "closed"):
            replay(RAW + [bogus], INITIAL)

    def test_no_money_before_pay(self):
        for stop in range(11, 18):
            self.assertEqual(replay(RAW, INITIAL, stop).cash, INITIAL)

    def test_revision_invalidates_previous_delivery(self):
        with self.assertRaisesRegex(ValueError, "without funded delivery"):
            replay(RAW[:6] + [RAW[7]], INITIAL)

    def test_cash_corruption_aborts_before_mutation(self):
        for amount in (-24999, -25001, -25000.0, True, -15000):
            book = replay(RAW, INITIAL, 17)
            bogus = copy.deepcopy(RAW[7])
            accepted(bogus)["effects"][0][1]["amount"] = amount
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                book.apply(bogus)
            self.assertEqual(book.cash, INITIAL)
            self.assertFalse(book.paid)
            book.apply(RAW[7])
            self.assertEqual(book.cash[6], 125000)

    def test_payment_requires_buyer_and_counter_consensus(self):
        for pos, actor in ((1, 1), (2, 6), (4, 3), (7, 6)):
            forged = copy.deepcopy(RAW)
            forged[pos]["event"]["id"] = actor
            with self.assertRaises(ValueError):
                replay(forged, INITIAL)
        with self.assertRaisesRegex(ValueError, "budget"):
            replay(RAW, INITIAL | {1: 24999})

    def test_cancel_deadline_and_offer_expiry(self):
        cancel = copy.deepcopy(RAW[-1])
        cancel["event"]["id"] = 4
        with self.assertRaisesRegex(ValueError, "cancellation"):
            replay(RAW[:-1] + [cancel], INITIAL)
        cancel["at"] += 2 * DAY
        self.assertEqual(replay(RAW[:-1] + [cancel], INITIAL).cash[4], 100000)
        with self.assertRaisesRegex(ValueError, "closed"):
            replay([RAW[0], dict(RAW[1], at=14 * DAY)], INITIAL)

    def test_no_worker_double_booking(self):
        with self.assertRaisesRegex(ValueError, "second open"):
            replay([RAW[0], dict(RAW[0], seq=12)], INITIAL)
        with self.assertRaisesRegex(ValueError, "limit"):
            replay([RAW[i] for i in (0, 9, 14, 19)], INITIAL)

    def test_unknown_cannot_be_resolved_by_prose(self):
        changed = copy.deepcopy(RAW)
        for row in changed:
            accepted(row)["note"] = "Эталонно выполнено. Диплом получен. Оплачено дважды."
        book = replay(changed, INITIAL)
        self.assertEqual(book.cash[6], 155000)
        self.assertEqual(profile(book, lambda _: None, 6, TUNE, Method(), 3, 32).sources, ())

    def test_invalid_witness(self):
        book = replay(RAW, INITIAL)
        for fields in (dict(deal=2), dict(worker=3), dict(delivery=15),
                       dict(at=-1), dict(at=1), dict(after_seq=18),
                       dict(operations=frozenset()), dict(result="nice")):
            proofs = observed(book)
            proofs.observed[17] = replace(proofs.observed[17], **fields)
            with self.subTest(fields=fields):
                self.assertFalse(profile(book, proofs.paid_work, 6, TUNE, Method(), 3, 32).stable)

    def test_causal_prefix_and_expiry(self):
        book = replay(RAW, INITIAL)
        proofs = observed(book)

        def at(day, through):
            return profile(book, proofs.paid_work, 6, TUNE, Method(), day, through)

        self.assertEqual(at(0, 32).sources, ())
        self.assertEqual(at(1, 32).sources, (18,))
        self.assertEqual(at(3, 27).sources, (18, 23))
        self.assertTrue(at(3, 28).stable)
        self.assertTrue(at(14, 32).stable)
        self.assertFalse(at(15, 32).stable)
        self.assertEqual(at(17, 32).sources, ())
        self.assertEqual(at(3, 28).minutes, 268)
        proofs.observed.clear()
        self.assertFalse(at(3, 28).stable)
        self.assertEqual(book.cash[6], 155000)

    def test_empty(self):
        self.assertEqual(Book(INITIAL).paid, [])
