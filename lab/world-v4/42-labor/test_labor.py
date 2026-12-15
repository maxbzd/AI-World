"""Unit, falsification and differential tests. None needs a save or network."""
from copy import deepcopy
import unittest

from book import Book
from cases import line_test, workshop
from facts import facts, role
from market import actual_desks, candidates, market, restaurants, terms


class Metrics(unittest.TestCase):
    def test_empty_denominator_not_zero(self):
        from run import aggregate
        rows = {v: market(workshop(), v, []) for v in "ABC"}
        summary = aggregate([rows])
        self.assertIsNone(summary["pooled"]["A"]["service"])
        self.assertIsNone(summary["pooled"]["A"]["turnover"])
        self.assertEqual(summary["comparisons"]["B"]["service"], {"n": 0, "mean": None})
        self.assertFalse(summary["comparisons"]["C"]["passes"])

    def test_vote_per_world_not_per_vacancy(self):
        from run import aggregate
        x = workshop()
        base = market(x, "A")
        rows = []
        for exposed, effect in ((100, 10), (1000, -10)):
            a = dict(base, served=exposed//2, demand=exposed)
            rows.append(dict(A=a, B=dict(a, served=a["served"] + effect), C=a))
        summary = aggregate(rows)
        self.assertEqual(summary["pooled"]["B"]["service"], 50)
        self.assertEqual(summary["comparisons"]["B"]["service"]["mean"], 4.5)


class Reconciliation(unittest.TestCase):
    def setUp(self):
        self.b = Book({1: 500, 2: 600}, 8050)
        self.b.hire(0, 9, 1, 100)

    def pay(self):
        self.b.pay(0, 9, 1, 2040, 360, 150, 2700)

    def test_net_and_gross(self):
        self.pay()
        self.assertEqual(self.b.audit(), (81, 2550))
        self.assertEqual((self.b.cash[1], self.b.cash["tax"]), (400, 19))

    def test_negative_and_unfunded(self):
        for n in (-1, 501):
            with self.assertRaises(ValueError):
                self.b.move(0, 1, "costs", n, "fixed")
        self.b.move(0, 1, "costs", 401, "fixed")
        before = deepcopy(vars(self.b))
        with self.assertRaises(ValueError):
            self.pay()
        self.assertEqual(vars(self.b), before)

    def test_duplicate_transfer(self):
        self.b.move(0, 1, "costs", 20, "fixed")
        with self.assertRaises(ValueError):
            self.b.move(0, 1, "costs", 20, "fixed")

    def test_double_booking(self):
        with self.assertRaises(ValueError):
            self.b.hire(0, 9, 2, 120)
        self.pay()
        with self.assertRaises(ValueError):
            self.pay()
        self.b.end(0, 9, 1)
        with self.assertRaises(ValueError):
            self.b.hire(0, 9, 2, 100)
        self.b.hire(1, 9, 2, 120)
        self.b.pay(1, 9, 2, 2400, 0, 150, 2700)
        self.assertEqual(self.b.audit(), (178, 5100))

    def test_post_exit(self):
        self.b.end(0, 9, 1)
        with self.assertRaises(ValueError):
            self.pay()
        self.assertEqual(self.b.audit(), (0, 0))

    def test_reject_one_kop_discrepancy(self):
        self.pay()
        self.b.cash["tax"] += 1
        self.b.cash[1] -= 1
        with self.assertRaises(ValueError):
            self.b.audit()

    def test_replay_wrong_payer(self):
        self.pay()
        row = list(self.b.journal[-1])
        row[3] = 2
        self.b.journal[-1] = tuple(row)
        with self.assertRaises(ValueError):
            self.b.audit()

    def test_replay_dismissal_before_payment(self):
        self.pay()
        self.b.journal.insert(1, (0, "end", 9, 1))
        with self.assertRaises(ValueError):
            self.b.audit()

    def test_extra_hours_rejected(self):
        with self.assertRaises(ValueError):
            self.b.pay(0, 9, 1, 2400, 360, 150, 3000)

    def test_short_training_cannot_extend_paid_week(self):
        with self.assertRaises(ValueError):
            self.b.pay(0, 9, 1, 2400, 120, 150, 2700)

    def test_replay_fabricated_minutes(self):
        self.pay()
        row = list(self.b.journal[-1])
        row[6:8] = (2340, 60)
        self.b.journal[-1] = tuple(row)
        with self.assertRaises(ValueError):
            self.b.audit()

    def test_unclassified_debit_cannot_bypass_payroll(self):
        with self.assertRaises(ValueError):
            self.b.move(0, 1, "worker:9", 100, "other")


class Offers(unittest.TestCase):
    def setUp(self):
        self.x = workshop()
        self.p = self.x["residents"][0]
        self.f = self.x["firms"][0]
        self.d = actual_desks(self.x)[0]

    def test_owner_and_employee_and_minor(self):
        self.f["owner"] = 1
        self.assertNotIn(1, candidates(self.x))
        self.f["owner"] = 99
        for change in ({"age": 17}, {"employer": 7}, {"student": True},
                       {"available": False}, {"schedule": "freelance"}):
            copy = deepcopy(self.x)
            copy["residents"][0].update(change)
            self.assertNotIn(1, candidates(copy))

    def test_missing_data_do_not_signal_willingness(self):
        self.p.update(title=None, wage=0)
        self.assertEqual(role(self.p), "unknown")
        self.assertNotIn(1, candidates(self.x))
        self.x["audit"]["log"].append(["2019-05-31", 1, "search"])
        self.assertNotIn(1, candidates(self.x))
        self.x["audit"]["log"].append(["2019-06-14", 1, "search"])
        self.assertIn(1, candidates(self.x))

    def test_branch_location_and_time(self):
        self.p["city"] = "warsaw"
        self.assertEqual(terms(self.p, self.d, 275000, "A"), "location")
        self.p.update(city="kyiv", district="away")
        self.assertEqual(terms(self.p, self.d, 275000, "A"), "hours")
        self.p.update(family=False)
        self.assertEqual(terms(self.p, self.d, 275000, "A").travel, 450)
        self.p.update(schedule="part_time")
        self.assertEqual(terms(self.p, self.d, 275000, "C"), "hours")

    def test_same_title_insufficient(self):
        self.p["skills"]["engineering"] = 15
        self.assertEqual(terms(self.p, self.d, 275000, "C"), "skills")

    def test_refusal_respected(self):
        denied = market(workshop(seed=2), "A", weeks=4)
        self.assertEqual((denied["hires"], denied["refused"], denied["vacant"]), (0, 1, 4))
        self.assertEqual(denied["net"], 4 * 100625)  # only the existing job

    def test_pay_response(self):
        self.p.update(wage=1_100_000)
        self.assertEqual(market(self.x, "A", weeks=3)["hires"], 0)
        trace = []
        self.assertEqual(market(self.x, "B", weeks=3, trace=trace)["hires"], 1)
        self.assertEqual(trace[0], [2, "accept", (1, 0), 1, 302500, 0])

    def test_training_buys_time_not_free_output(self):
        self.p["skills"]["engineering"] = 18
        self.assertEqual(market(self.x, "A")["served"], 0)
        result = market(self.x, "C", weeks=3)
        self.assertEqual((result["trainee_minutes"], result["served"]), (720, 24))
        self.assertEqual((result["minutes"], result["receipts"]), (7650, 3))
        self.assertEqual((result["net"], result["completed"]), (3*221375, 1))

    def test_ready_worker_under_training_policy_needs_no_mentor_fee(self):
        self.f["cash"] = 3*self.f["base"] + self.f["base"]//25
        self.assertEqual(market(self.x, "A", weeks=1)["hires"], 1)
        self.assertEqual(market(self.x, "C", weeks=1)["hires"], 1)
        self.p["skills"]["engineering"] = 18
        self.assertEqual(market(self.x, "C", weeks=1)["hires"], 0)

    def test_two_new_positions_do_not_reuse_a_reserve(self):
        self.f.update(cash=4*self.f["base"], target=2)
        self.x["residents"].append(dict(self.p, id=2))
        counts = []
        for seed in range(1, 24):
            self.x.update(seed=seed)
            counts.append(market(self.x, "A", weeks=1)["hires"])
        self.assertEqual(max(counts), 1)

    def test_custom_name_does_not_override_schedule(self):
        self.p.update(title="student", custom=True)
        self.assertEqual(role(self.p), "outside_proxy")

    def test_insolvent_desk_not_funded_by_worker(self):
        self.f["cash"] = 0
        result = market(self.x, "B")
        self.assertEqual((result["hires"], result["insolvent"], result["vacant"]), (0, 1, 12))
        self.assertEqual(result["net"], 12*100625)

    def test_loss_recorded(self):
        r = market(workshop(seed=537), "A", weeks=4)
        self.assertEqual((r["lost"], r["separations"], r["receipts"]), (1, 1, 1))
        keep = market(workshop(seed=537), "A", desks=[], weeks=4)
        self.assertEqual((r["lost_weeks"], r["net"], keep["net"]), (3, 221375, 402500))
        self.assertLess(r["net"], keep["net"])

    def test_specialty_on_existing_team(self):
        data = line_test()
        self.assertEqual(data["enabled"], data["alias"])
        self.assertEqual(data["enabled"]["net"], data["disabled"]["net"])
        self.assertGreater(data["enabled"]["served"], data["disabled"]["served"])
        self.assertEqual(data["no_evidence"]["special"], 0)
        self.assertEqual(data["enabled"]["separations"], 0)

    def test_no_new_specialty_without_need(self):
        self.assertEqual(line_test()["low_load"]["special"], 0)

    def test_competing_kitchens_do_not_triple_cook(self):
        self.p["skills"]["cooking"] = 60
        result = market(self.x, "A", restaurants(self.x, 3))
        self.assertLessEqual(result["filled"], 12)
        self.assertEqual(result["filled"]+result["vacant"], 36)
        self.assertGreater(result["served"], 0)

    def test_no_seats_no_supply(self):
        r = market(self.x, "B", [])
        self.assertEqual((r["demand"], r["served"], r["seats"]), (0, 0, 0))

    def test_same_world_reordered(self):
        self.p["skills"]["cooking"] = 60
        before = deepcopy(self.x)
        self.assertEqual(market(self.x, "A", restaurants(self.x, 3)),
                         market(self.x, "A", restaurants(self.x, 3)[::-1]))
        self.assertEqual(self.x, before)

    def test_repeated_desk_cannot_multiply_budget(self):
        with self.assertRaises(ValueError):
            market(self.x, "A", [self.d, self.d])

    def test_no_payment_inferred_from_title(self):
        self.x["audit"].update(inside=0, outside=0, events=0, repeat_month=[])
        self.f["products"] = 0
        self.p.update(custom=False, net_wages=0)
        self.assertEqual(facts(self.x)["external_pay"], 0)
        self.p["net_wages"] = 100
        with self.assertRaises(ValueError):
            facts(self.x)


if __name__ == "__main__":
    unittest.main()
