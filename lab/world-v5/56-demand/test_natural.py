"""Regression probes on synthetic receipts, not additional natural observations."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import json
import sqlite3
import unittest

from natural import Audit, DAY, INTERVIEW, audit, economic_windows, is_repeat, totals
from trace56 import Death, END, Point, Step, crosscheck


def event(seq, who, op, mail="", *, at=None, peer=0, amount=30000, ok=True, **payload):
    p = dict(kind="society", op=op, **payload)
    if op != "offer":
        p.setdefault("deal", 1)
    if op == "pay":
        effects = [(who, dict(type="cash", amount=-amount)),
                   (peer, dict(type="cash", amount=amount))]
    else:
        effects = [(who, dict(type="message", to=peer, text=mail))]
    return Step(Point(seq, 0, at if at is not None else seq), who,
                dict(primitive=p, ok=ok, minutes=10 if op == "pay" else 67, effects=effects))


def rows():
    return [
        event(1, 1, "offer", "Заказ №1 за 250 ₴ на 10 дн. " + INTERVIEW,
              to=2, peer=2, brief=INTERVIEW, fee=250, days=10),
        event(2, 2, "counter", "№1 предлагаю 300 ₴ за 12 дн. Вариант №2",
              peer=1, fee=300, days=12),
        event(3, 1, "accept", "№1. 300 ₴, срок 12 дн.", peer=2),
        event(4, 2, "deliver", "№1 готово. А? Б? В?", peer=1, text="А? Б? В?"),
        event(5, 1, "pay", peer=2),
    ]


def paid():
    a = Audit()
    for row in rows():
        a.order(row)
    return a.deals[1]


class Ledger(unittest.TestCase):
    def test_report_can_be_read_twice_including_empty_world(self):
        a = Audit()
        self.assertEqual(a.end()["count"]["active_job"], 0)
        for event in rows():
            a.order(event)
        one = deepcopy(a.end())
        self.assertEqual(one, a.end())

    def test_not_repeat_if_same_broad_family_different_brief(self):
        initial = paid()
        other = replace(initial, id=2, offer=Point(10, 0, 10), brief="Музыкальная заставка")
        self.assertFalse(is_repeat(initial, other))

    def test_minimum_counts_worlds_not_jobs_and_requires_two_families(self):
        def world(family):
            return dict(count={"different_job": 50}, candidate_families=[family], paid_text_hashes=[])

        first = [world("city") for _ in range(4)]
        self.assertFalse(totals(first)["screening_min_met"])
        first[0] = world("care")
        self.assertFalse(totals(first[:3])["screening_min_met"])
        self.assertTrue(totals(first)["screening_min_met"])

    def test_terms_final_not_offer(self):
        c = audit(rows())["count"]
        self.assertEqual((c["pay"], c["receipts_minor"]), (1, 30000))

    def test_payment_requires_two_legs_only_once(self):
        for mutate in (
            lambda x: x[-1].effects.pop(),
            lambda x: x[-1].effects.extend(deepcopy(x[-1].effects)),
            lambda x: x[-1].effects[0][1].update(amount=-29999),
            lambda x: x[-1].effects.__setitem__(1, (3, x[-1].effects[1][1])),
            lambda x: x[-1].action.update(ok=False),
            lambda x: x.append(x[-1]),
            lambda x: x.pop(3),
            lambda x: x.pop(1),
        ):
            steps = rows()
            mutate(steps)
            with self.assertRaises(ValueError):
                audit(steps)

    def test_unreviewed_brief_unknown_mail_and_bad_consents(self):
        for mutate in (
            lambda x: x[0].p.update(brief="other"),
            lambda x: x[0].effects[0][1].update(text="№11 за 250 ₴ на 10 дн. " + INTERVIEW),
            lambda x: x[1].effects[0][1].update(text="Вариант без номера"),
            lambda x: x[2].effects[0][1].update(text="№1. 250 ₴, срок 12 дн."),
            lambda x: x[3].p.update(text="changed"),
            lambda x: x[1].p.update(fee=999999),
            lambda x: setattr(x[1], "who", 1),
            lambda x: setattr(x[2], "who", 9),
        ):
            chain = rows()
            mutate(chain)
            with self.assertRaises(ValueError):
                audit(chain)

    def test_valid_stages_do_not_require_success(self):
        x = rows()
        self.assertEqual(audit(x[:1])["count"]["unpaid_expired"], 1)
        x[0].point = Point(1, 0, END-1)
        self.assertEqual(audit(x[:1])["count"]["unpaid_offered"], 1)
        self.assertEqual(audit(rows()[:3])["count"]["unpaid_working"], 1)
        self.assertEqual(audit(rows()[:4])["count"]["delivered_unpaid"], 1)

    def test_rejection_and_cancellation_are_not_expiration(self):
        x = rows()[:1] + [event(2, 2, "cancel", "Стоп №1.", peer=1)]
        self.assertEqual(audit(x)["count"]["cancel_by_worker"], 1)
        x[-1].action.update(ok=False, effects=[])
        c = audit(x)["count"]
        self.assertEqual((c["rejected_cancel"], c["cancel"], c["unpaid_expired"]), (1, 0, 1))
        x = rows()[:3] + [event(4, 1, "cancel", "Стоп №1.", peer=2)]
        with self.assertRaises(ValueError):
            audit(x)

    def test_death_stops_open_jobs_not_paid_jobs(self):
        dead = Death(Point(6, 0, 6), 1)
        self.assertEqual(audit(rows()[:3] + [dead])["count"]["unpaid_bereaved"], 1)
        self.assertEqual(audit(rows() + [dead])["count"]["unpaid_bereaved"], 0)
        with self.assertRaises(ValueError):
            audit(rows()[:3] + [dead] + rows()[3:])

    def test_allowed_but_late_on_deadline(self):
        x = rows()
        due = 3 + 12 * DAY
        x[3].point, x[4].point = Point(4, 0, due), Point(5, 0, due+7*DAY)
        c = audit(x)["count"]
        self.assertEqual((c["pay"], c["paid_late_delivery"], c["paid_late_review"],
                          c["paid_within_both"]), (1, 1, 1, 0))

    def test_revision_keeps_first_exposure(self):
        a = Audit()
        steps = rows()[:4] + [event(5, 1, "revise", "№1 доработать", peer=2, feedback="новое")]
        next_delivery = event(6, 2, "deliver", "№1 готово. Новое", peer=1)
        next_delivery.p.update(text="Новое")
        for step in (*steps, next_delivery, event(7, 1, "pay", peer=2)):
            a.order(step)
        self.assertEqual(a.deals[1].first_delivery.seq, 4)
        self.assertEqual(a.deals[1].delivered.seq, 6)
        self.assertEqual(a.end()["count"]["attempted"], 1)

    def test_repeat_requires_direction_precedence_and_family(self):
        a = paid()
        b = replace(a, id=2, offer=Point(10, 0, 10))
        self.assertTrue(is_repeat(a, b))
        for bad in (replace(b, worker=1, buyer=2), replace(b, family="city"),
                    replace(b, offer=Point(6, 0, 5)), replace(b, offer=Point(2, 0, 10))):
            self.assertFalse(is_repeat(a, bad))

    def test_synthetic_open_pair_not_future_or_completed(self):
        a = Audit()
        source = paid()
        b = replace(source, id=2, worker=1, buyer=3, family="city", phase="working",
                    offer=Point(0, 0, -2), accepted=Point(0, 1, -1),
                    first_delivery=None, delivered=None, paid=None)
        for target, expected in (
            (b, 1), (replace(b, buyer=2), 0), (replace(b, family="creative"), 0),
            (replace(b, accepted=Point(0, 1, 1)), 0),
            (replace(b, accepted=Point(9, 0, -1)), 0),
            (replace(b, first_delivery=Point(3, 0, 3)), 0),
            (replace(b, cancelled=Point(4, 0, 4)), 0),
        ):
            a = Audit()
            a.deals = {1: source, 2: target}
            self.assertEqual(a.end()["count"]["different_job"], expected)

    def test_window_is_not_one_client_or_a_repeat_on_another_day_only(self):
        a = paid()
        b = replace(a, id=2, buyer=3, offer=Point(10, 0, DAY), paid=Point(13, 0, DAY+30))
        c = replace(a, id=3, offer=Point(20, 0, 16*DAY), paid=Point(25, 0, 16*DAY+20))
        self.assertEqual(economic_windows([a, b, c]), 1)
        self.assertEqual(economic_windows([a, replace(b, buyer=1), c]), 0)
        self.assertEqual(economic_windows([a, b, replace(c, buyer=9)]), 0)
        self.assertEqual(economic_windows([a, b, replace(c, paid=Point(25, 0, 28*DAY))]), 0)

    def test_sql_audit_catches_omitted_member_of_group(self):
        x = rows()
        db = sqlite3.connect(":memory:")
        try:
            db.execute("create table events(kind,payload)")
            db.execute("insert into events values('action_resolved',?)",
                       [json.dumps(dict(actions=[a.action for a in x]))])
            crosscheck(db, x)
            with self.assertRaises(ValueError):
                crosscheck(db, x[:-1])
            x[-1].effects.clear()
            with self.assertRaises(ValueError):
                crosscheck(db, x)
        finally:
            db.close()


class Initiative(unittest.TestCase):
    @staticmethod
    def sample():
        def idea(seq, who, incoming, card, effects=None, minutes=30):
            return Step(Point(seq, 0, seq*10), who, {
                "primitive": {"kind": "initiative", "action": incoming},
                "effects": [(who, dict(type="initiative", record=card)), *(effects or [])],
                "ok": True, "minutes": minutes})

        def start(seq, who, field):
            return dict(id=seq, owner=who, field=field, need="нужно: " + field,
                        created=seq*10, partner=None, owner_work=False, stage="draft")

        def propose(card):
            return idea(card["id"], card["owner"],
                        dict(op="propose", field=card["field"], need=card["need"]),
                        {"Save": {"card": card}})

        own, source = start(1, 1, "photo"), start(2, 2, "transport")
        ready = dict(source, stage="published", partner=3, fee_uah=15, owner_work=True)
        entry = dict(activity="experience", minutes=60, at=40, subject="transport", change=0)
        return [propose(own), propose(source),
                idea(3, 2, dict(op="publish", id=2), {"Save": {"card": ready}}),
                idea(4, 1, dict(op="adopt", id=2), {"Use": {"id": 2}}, [
                    (1, dict(type="cash", amount=-1500)),
                    (2, dict(type="cash", amount=750)), (3, dict(type="cash", amount=750)),
                    (1, dict(type="life", record={"change": "session", "entry": entry})),
                ], 60)]

    def test_purchase_is_not_proof_of_learning(self):
        c = audit(self.sample())["count"]
        self.assertEqual((c["different_topic"], c["paid_uses"], c["paid_use_no_gain"]), (1, 1, 1))
        self.assertEqual(c["pay"], 0)

    def test_late_goal_does_not_count(self):
        history = self.sample()
        history[0].point = Point(1, 0, 25)
        history[0].effects[0][1]["record"]["Save"]["card"]["created"] = 25
        self.assertEqual(audit(history)["count"]["different_topic"], 0)

    def test_no_duplicate_claims_or_missing_coauthor(self):
        for mutate in (
            lambda x: x.append(x[-1]),
            lambda x: x[-1].effects.pop(3),
            lambda x: x[-1].effects.pop(),
            lambda x: x[-1].effects[-1][1]["record"]["entry"].update(subject="photo"),
            lambda x: x.insert(-1, Death(Point(3, 1, 35), 3)),
            lambda x: x[-1].effects[0][1]["record"]["Use"].update(id=1),
            lambda x: x[2].effects[0][1]["record"]["Save"]["card"].update(owner=7),
        ):
            steps = self.sample()
            mutate(steps)
            with self.assertRaises(ValueError):
                audit(steps)
