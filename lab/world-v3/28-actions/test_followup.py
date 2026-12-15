"""Negative and boundary controls on demonstration seeds only."""
from copy import deepcopy
from dataclasses import replace
from unittest import TestCase, main
from unittest.mock import patch

from engine import Bridge, Journal
from experiment import World, observe, run
from followup import evaluate
from planner import FEE, MAX_WINDOWS
from scheduling import (
    Announcement, Conditions, POLICIES, announce, choose_contact, delivered,
)


def slots(*n):
    return tuple(n) + (60,) * (MAX_WINDOWS - len(n))


class FollowupTrials(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bridge = Bridge()
        cls.addClassCleanup(cls.bridge.close)

    def action(self, mode="pack", *, needs=("fee", "release", "notice", "rest"),
               window=9, actual=(0, 0), said=(), room=slots(), restart=None, **world):
        result = run(self.bridge, dict(needs=list(needs), windows=window),
                     World(28939, **world), policy=POLICIES[mode],
                     conditions=Conditions(actual, said, room),
                     restart_at=restart, include_log=True)
        self.assertFalse(result["double"] or result["false_success"])
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["calls"], 0)
        owner_turns = 0
        for row in result["records"]:
            ev = row["event"]
            if ev["id"] != 1:
                continue
            owner_turns += 1
            cap = room[row["minute"] // 120]
            self.assertLessEqual(sum(a["minutes"] for a in ev["actions"]), cap)
            self.assertLessEqual(len(ev["actions"]), 4)
            if len(ev["actions"]) > 1:
                self.assertTrue(all(a["primitive"]["kind"] in
                                    ("collaborate", "post", "message", "spend_time")
                                    for a in ev["actions"]))
        self.assertEqual(result["owner_decisions"], owner_turns)
        return result

    def test_pack_then_recheck_each_paid_or_dependent_step(self):
        old = self.action("graph", window=5)
        new = self.action(window=5)
        self.assertEqual((old["reason"], new["reason"]), ("deadline", "complete"))
        first = new["records"][0]
        self.assertEqual([a["primitive"]["kind"] for a in first["event"]["actions"]],
                         ["collaborate", "message", "spend_time"])
        self.assertEqual(new["proof"]["notice"], new["proof"]["rest"])
        self.assertLess(new["proof"]["draft"][-1], new["proof"]["release"][-1])
        self.assertLess(new["proof"]["release"][-1], new["proof"]["fee"][-1])
        fee = new["records"][-1]
        self.assertEqual(len(fee["event"]["actions"]), 1)
        self.assertEqual(fee["state"]["cash"], [0, FEE, 0, 0])

    def test_bounded_slot_can_pack_post_and_notice_without_unproven_dependencies(self):
        r = self.action(needs=("release", "notice"), room=slots(25, 60, 60, 25))
        row = r["records"][-1]
        self.assertEqual([a["primitive"]["kind"] for a in row["event"]["actions"]],
                         ["post", "message"])
        self.assertEqual(r["reason"], "complete")
        self.assertLessEqual(sum(a["minutes"] for a in row["event"]["actions"]), 25)
        self.assertEqual(r["proof"]["release"][-1], r["proof"]["notice"][-1])

    def test_zero_and_narrow_slots(self):
        r = self.action(room=slots(0, 20, 30, 40))
        self.assertEqual(r["trace"][0]["code"], "wait_time_budget")
        self.assertEqual(r["trace"][1]["batch"][0]["operation"], "notice")
        self.assertEqual(r["records"][0]["minute"], 180)
        self.assertEqual(r["reason"], "complete")
        for cap in range(0, 61):
            probe = self.action(needs=("notice", "rest"), room=slots(cap), window=1)
            self.assertLessEqual(probe["owner_minutes"], cap)

    def test_authorship_effect_snapshot_and_observed_time(self):
        j = Journal(self.bridge, 28941, FEE)
        announce(j, (Announcement(3, 1, 8), Announcement(2, 4, 8)))
        records = j.records
        self.assertEqual(delivered(j.origin, records, 0), ())
        self.assertEqual([a.peer for a in delivered(j.origin, records, 30)], [2])
        self.assertEqual([a.peer for a in delivered(j.origin, records, 60)], [2, 3])
        for mutate in (
                lambda r: r["event"].update(id=1),
                lambda r: r["event"]["actions"][0].update(effects=[]),
                lambda r: r["state"]["owner_inbox"].clear(),
                lambda r: r["state"]["cash"].__setitem__(0, 1501),
                lambda r: r["event"]["actions"][0].update(minutes=60),
                lambda r: r.update(seq=1000),
        ):
            fake = deepcopy(records)
            mutate(fake[0])
            with self.assertRaises(ValueError):
                delivered(j.origin, fake, 60)

    def test_future_expired_inactive_and_previously_tried_receipts_are_not_features(self):
        j = Journal(self.bridge, 28941, FEE)
        v = observe(j, True)
        calendar = POLICIES["calendar"]
        good = Announcement(3, 1, 8, 6, 31)
        delayed = Announcement(2, 4, 8, 7, 1)
        self.assertEqual(choose_contact(calendar, v, (good, delayed), 0), (3, (6, 7)))
        for x, obs, want in (
                (v, (replace(good, expires_at=0),), (2, ())),
                (v, (replace(good, minute=61),), (2, ())),
                (v, (replace(good, seq=0),), (2, ())),
                (replace(v, active=(1, 2, 4)), (good,), (2, ())),
                (replace(v, contacts=(2, 4)), (good,), (2, ())),
                (replace(v, tried=(3,)), (good,), (2, ())),
        ):
            self.assertEqual(choose_contact(calendar, x, obs, 0), want)
        self.assertEqual(choose_contact(calendar, v, (good, delayed)[::-1], 0), (3, (6, 7)))

    def test_information_improves_order_but_does_not_predict_willingness(self):
        said = (Announcement(2, 4, 8), Announcement(3, 1, 8))
        yes = self.action("calendar", actual=(4, 1), said=said, window=7)
        pack = self.action("pack", actual=(4, 1), said=said, window=7)
        no = self.action("calendar", actual=(4, 1), said=said, window=7,
                         replies=("no", "no"))
        self.assertEqual((yes["reason"], pack["reason"]), ("complete", "deadline"))
        self.assertEqual(no["records"][:3], yes["records"][:3])
        self.assertEqual(yes["trace"][0]["availability_seq"], (6, 7))
        self.assertNotIn("draft", no["proof"])
        self.assertEqual(no["spent_minor"], 0)

    def test_inaccurate_receipt_can_cost_a_full_goal(self):
        desired = (Announcement(2, 1, 8), Announcement(3, 4, 8))
        contradicted = tuple(replace(x, opens_at=5-x.opens_at) for x in desired)
        correct = self.action("calendar", actual=(1, 4), said=desired, window=7)
        wrong = self.action("calendar", actual=(1, 4), said=contradicted, window=7)
        no_signal = self.action("pack", actual=(1, 4), said=contradicted, window=7)
        self.assertEqual((correct["reason"], wrong["reason"], no_signal["reason"]),
                         ("complete", "deadline", "complete"))
        self.assertNotIn("fee", wrong["proof"])

    def test_same_possible_information_cannot_reveal_the_future(self):
        args = dict(needs=("fee", "release"), window=5)
        a = self.action(**args, replies=("yes", "no"))
        b = self.action(**args, replies=("no", "yes"))
        self.assertEqual(a["records"][0], b["records"][0])
        self.assertEqual((a["reason"], b["reason"]), ("complete", "deadline"))
        x = self.action("reverse", **args, replies=("yes", "no"))
        y = self.action("reverse", **args, replies=("no", "yes"))
        self.assertEqual((x["reason"], y["reason"]), ("deadline", "complete"))

    def test_timeout_cannot_accept_a_late_reply_before_scheduled_close(self):
        r = self.action(actual=(3, 1), room=slots(60, 60, 0), needs=("draft",))
        records = r["records"]
        self.assertEqual(records[1]["event"]["actions"][0]["primitive"]["kind"], "stop_project")
        self.assertEqual(records[1]["minute"], 420)
        self.assertFalse(any(row["event"]["id"] == 2 for row in records))
        self.assertEqual(r["reason"], "complete")

    def test_leave_costs_retained_across_peer_fallback(self):
        r = self.action(replies=("leave", "yes"))
        old = next(p for p in r["records"][-1]["state"]["projects"] if p["team"] == [1, 2])
        self.assertEqual((old["status"], old["effort"]), ("stopped", [60, 0]))
        self.assertGreater(r["owner_minutes"], self.action()["owner_minutes"] + 60)
        self.assertEqual(r["spent_minor"], FEE)

    def test_cancel_without_a_slot_does_not_claim_an_engine_close(self):
        r = self.action(cancel_at=2, room=slots(60, 60, 0))
        self.assertEqual(r["reason"], "cancelled")
        self.assertTrue(r["close_pending"])
        self.assertEqual(r["spent_minor"], 0)
        self.assertEqual(r["records"][-1]["state"]["projects"][0]["status"], "active")
        self.assertEqual(r["windows"], 2)

    def test_cancel_before_and_after_exactly_one_debit(self):
        args = dict(needs=("fee", "release", "rest"), room=slots(25, 60, 60, 21, 25, 60))
        before = self.action(**args, cancel_at=4)
        after = self.action(**args, cancel_at=5)
        self.assertEqual(before["reason"], after["reason"])
        self.assertEqual(before["reason"], "cancelled")
        self.assertEqual((before["spent_minor"], after["spent_minor"]), (0, FEE))
        self.assertNotIn("rest", after["proof"])
        self.assertIn("fee", after["proof"])

    def test_denied_fee_and_exact_resources_competition(self):
        blocked = self.action(approved=False)
        self.assertEqual((blocked["reason"], blocked["spent_minor"]), ("unauthorized", 0))
        limited = self.action(competing_at=2)
        self.assertEqual((limited["reason"], limited["spent_minor"]), ("funds", FEE))
        self.assertIn("other", limited["proof"])
        self.assertNotIn("fee", limited["proof"])
        spare = self.action(competing_at=2, cash=2*FEE)
        self.assertEqual((spare["reason"], spare["spent_minor"]), ("complete", 2*FEE))
        no_slot = self.action(competing_at=2, room=slots(60, 60, 0))
        self.assertNotIn("other", no_slot["proof"])
        self.assertEqual(no_slot["spent_minor"], FEE)

    def test_act_and_delivery_idempotent_including_payment_and_restart(self):
        setup = dict(actual=(4, 1), said=(Announcement(2, 4, 8), Announcement(3, 1, 8)))
        original = self.action("calendar", **setup)
        act = Journal.act

        def duplicated(j, key, minute, actor, intent, steps):
            row = act(j, key, minute, actor, intent, steps)
            self.assertFalse(j.deliver(deepcopy(row), minute))
            self.assertEqual(act(j, key, minute, actor, intent, steps), row)
            return row

        with patch.object(Journal, "act", duplicated):
            for w in range(original["windows"]):
                with self.subTest(w=w):
                    self.assertEqual(self.action("calendar", **setup, restart=w), original)

    def test_generator_is_paired_and_invalid_hints_cannot_change_policy(self):
        d = evaluate(self.bridge, "dev")
        self.assertEqual(d["aggregate"]["n"], 80)
        for stratum in ("none", "expired"):
            self.assertEqual(d["by_notice"][stratum]["wins_losses"]["calendar_vs_pack"], [0, 0])


if __name__ == "__main__":
    main(verbosity=2)
