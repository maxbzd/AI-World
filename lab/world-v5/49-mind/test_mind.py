import unittest
from unittest.mock import patch

from audit import gates
from episodes import Episodes, constraints
from order import presentation
from cases import holdout, challenge
from receipt import outcome, compact
from local import Local
from measure import evidence, quant, variety, weekly
from policy import choices, decide, fork, prompt, translate


def facts(**change):
    return (
        dict(
            age=27,
            job="baker",
            pay=True,
            cash=4500,
            energy=75,
            fitness=68,
            skill=48,
            mood=71,
            busy=False,
            brief="",
            family=False,
            contact=True,
        )
        | change
    )


def fixture(text, complete=True):
    return lambda *_: dict(complete=complete, text=text)


class Tests(unittest.TestCase):
    def test_split(self):
        items = list(holdout())
        self.assertEqual((len(items), len(set(x.seed for x in items))), (60, 50))
        for a, b in zip(items[40::2], items[41::2]):
            self.assertEqual(a.seed, b.seed)
            self.assertEqual(sum(a.card[k] != b.card[k] for k in a.card), 1)
            self.assertFalse(set(a.accepts) & set(b.accepts))

    def test_tape(self):
        call = dict(request="abcd", text="work", input=40, output=2, complete=True, seconds=1.5)
        row = dict(elapsed=2, choices=[call], seed=7, sha="hello")
        record = compact(dict(rows=[row], meta=dict(source="live"), summary={}))
        self.assertEqual(record["calls"], [call])
        self.assertEqual(record["outcome"], outcome([row | dict(elapsed=5)]))
        self.assertNotEqual(record["outcome"], outcome([row | dict(sha="bye")]))
        self.assertNotEqual(
            record["outcome"], outcome([row | dict(choices=[call | dict(text="sleep")])])
        )
        with self.assertRaises(ValueError):
            compact(dict(meta=dict(source="replay")))

    def test_separate_challenge(self):
        self.assertTrue({c.seed for c in challenge()}.isdisjoint({c.seed for c in holdout()}))
        self.assertEqual(len(list(challenge())), 12)

    def test_never_parse_prefix(self):
        for phrase in (
            "work and get rich",
            "train",
            "sleep+rest+exercise",
            "not work",
            "meet #999",
            "defer+work",
            "study+study",
            "buy 500",
            "sleep\nwork",
            "",
        ):
            self.assertEqual(translate(phrase), "invalid")
        self.assertEqual(translate("I will take a break."), "rest")

    def test_no_work_without_pay(self):
        for view in (facts(job=None), facts(pay=False)):
            self.assertFalse(any("work" in p for p in choices(view)))
            self.assertTrue(decide("B", view, fixture("work"))["outside"])

    def test_no_hidden_knowledge(self):
        v = facts(contact=False)
        self.assertTrue(decide("B", v, fixture("message"))["outside"])
        self.assertEqual(decide("C", v, fixture("meet"))["code"], "invalid")
        self.assertEqual(prompt(v, True), prompt(v | dict(secret="abc", id=777), True))

    def test_open_combination(self):
        self.assertEqual(decide("C", facts(), fixture("rest+exercise"))["code"], "rest+exercise")

    def test_incomplete(self):
        self.assertEqual(decide("B", facts(), fixture("study", False))["code"], "invalid")

    def test_no_network_fallback(self):
        with patch("local.http.client.HTTPConnection") as conn:
            server = Local.__new__(Local)
            server.port, server.key = 1, "temporary"
            conn.return_value.getresponse.return_value.status = 302
            with self.assertRaises(ValueError):
                server("text", None)
            conn.assert_called_once_with("127.0.0.1", 1, timeout=90)
            self.assertEqual(conn.return_value.request.call_count, 1)

    def test_no_routine_calls(self):
        for arm in "ADE":
            self.assertEqual(decide(arm, facts(), None)["code"], "stock")
        self.assertIsNone(fork(facts(energy=5, busy=True)))

    def test_gate_is_not_a_substring(self):
        self.assertIsNone(fork(facts(brief="family career tracks")))
        self.assertIsNone(fork(facts(brief="I care about my career")))
        self.assertEqual(fork(facts(brief="Family care.")), ("decline", "defer"))
        self.assertEqual(fork(facts(brief="Встреча отменена.")), ("message", "defer"))

    def test_pair_wage_does_not_change_schedule(self):
        # Custom titles would switch from freelance to shifts in the adapter.
        for case in holdout():
            if case.name.startswith("P07"):
                self.assertEqual(case.card["job"], "teacher")

    def test_no_bonus_for_silence_or_loss_of_variety(self):
        reference = dict(single=5, pairs=2, active=60, executed=50, unknown=0, variety=[0.5, 0.8])
        bad = reference | dict(active=0, executed=0, single=8, variety=[0.45, 0.5])
        result = gates({"A": reference, "B": bad}, "B")
        for field in ("single_10pp", "executability", "variety"):
            self.assertFalse(result[field])
        good = reference | dict(single=9)
        self.assertTrue(all(gates({"A": reference, "E": good}, "E").values()))

    def test_order_interventions_are_orthogonal(self):
        source = prompt(facts(), True)
        allowed = choices(facts())
        self.assertEqual(presentation(source, allowed, False, False), (source, allowed))
        text, same = presentation(source, allowed, True, False)
        self.assertEqual(same, allowed)
        self.assertNotEqual(text, source)
        self.assertEqual(presentation(source, allowed, False, True), (source, allowed[::-1]))
        self.assertEqual(presentation(source, allowed, True, True), (text, allowed[::-1]))

    def test_episode_filter(self):
        f = Episodes()

        def code(**changes):
            return f("E", facts(**({"id": 1, "skill": 18} | changes)), None)["code"]

        self.assertEqual(code(), "study")
        self.assertEqual(code(), "stock")
        self.assertEqual(code(id=2), "study")
        self.assertEqual(code(fitness=5), "exercise")
        self.assertEqual(code(fitness=5), "stock")
        self.assertEqual(code(cash=0), "work")
        self.assertEqual(code(cash=0), "work")
        self.assertEqual(code(), "stock")
        self.assertEqual(code(skill=25), "stock")
        self.assertEqual(code(), "study")
        self.assertEqual(code(fitness=5), "exercise")

    def test_episode_does_not_cancel_paid_work_by_negation_alone(self):
        person = facts(id=8, cash=100)
        f = Episodes()
        self.assertEqual(
            f(
                "E",
                person | dict(brief="Сегодня некому забрать сына. Не могу выйти на подработку."),
                None,
            )["code"],
            "decline",
        )
        self.assertEqual(
            f("E", person | dict(brief="Не могу отказаться. Пойду работать сверхурочно."), None)[
                "code"
            ],
            "work",
        )
        self.assertEqual(len({c.seed for c in constraints()}), 12)

    def test_real_fork(self):
        self.assertEqual(decide("D", facts(energy=4), fixture("work"))["code"], "sleep")
        self.assertEqual(decide("D", facts(energy=4), fixture("rest"))["code"], "rest")

    def test_habits_not_score_penalty(self):
        self.assertEqual(variety([[0, 1, "work"], [1, 1, "work"]]), [0.5, None])
        self.assertEqual(quant([5, 2, 3]), [3, 5])

    def test_reject_cash_mismatch(self):
        case = next(holdout())
        record = {"before": {"cash": 5}, "after": {"cash": 10}, "actions": []}
        with self.assertRaises(ValueError):
            evidence(case, record, "work")

    def test_no_automatic_credit_for_plan_or_pause(self):
        case = next(holdout())
        record = {"before": {"cash": 0}, "after": {"cash": 0}, "actions": []}
        self.assertFalse(evidence(case, record, "defer")["passed"])
        record["actions"] = [
            dict(
                primitive={"kind": "spend_time", "activity": "work_extra"},
                effects=[],
                minutes=90,
                ok=True,
                note="proposal",
            )
        ]
        self.assertFalse(evidence(case, record, "work")["passed"])

    def test_no_show_costs_time_without_a_meeting(self):
        case = next(x for x in holdout() if x.name == "P04a")
        record = {
            "before": {"cash": 0},
            "after": {"cash": 0},
            "actions": [
                dict(
                    primitive={"kind": "meet", "who": 2},
                    effects=[],
                    minutes=75,
                    ok=True,
                    note="went to walk, but they did not turn up",
                )
            ],
        }
        s = evidence(case, record, "meet")
        self.assertTrue(s["executed"])
        self.assertFalse(s["passed"])

    def test_stock_decomposition_failure_is_an_attempt(self):
        record = dict(before=dict(cash=0), after=dict(cash=0), actions=[], intent="study")
        scored = evidence(next(holdout()), record, "stock")
        self.assertTrue(scored["attempted"])
        self.assertFalse(scored["executed"])

    def test_full_sleep_and_gym(self):
        ex = next(x for x in holdout() if x.name == "S06")
        rest = next(x for x in holdout() if x.name == "S03")

        def action(p, minutes):
            return dict(primitive=p, minutes=minutes, effects=[], ok=True, note="test")

        record = dict(
            before=dict(cash=100, energy=10, fitness=20),
            after=dict(cash=100, energy=72, fitness=21),
        )
        record["actions"] = [action(dict(kind="spend_time", activity="sleep"), 480)]
        self.assertTrue(evidence(rest, record, "stock")["passed"])
        record["actions"] = [action(dict(kind="buy", category="gym_membership_month"), 30)]
        self.assertFalse(evidence(ex, record, "stock")["passed"])
        record["actions"].append(action(dict(kind="spend_time", activity="exercise"), 60))
        self.assertTrue(evidence(ex, record, "stock")["passed"])
        record["actions"][0]["ok"] = False
        self.assertFalse(evidence(ex, record, "stock")["passed"])

    def test_reject_unknown_recipient_inside_an_event(self):
        record = dict(
            before=dict(cash=100),
            after=dict(cash=100),
            actions=[
                dict(
                    primitive=dict(kind="host_event", guests=[2, 42]),
                    minutes=60,
                    effects=[],
                    ok=True,
                    note="test",
                )
            ],
        )
        self.assertTrue(evidence(next(holdout()), record, "stock")["unknown"])

    def test_stock_reminder_is_not_a_second_activity(self):
        case = next(x for x in holdout() if x.name == "S05")
        actions = [
            dict(primitive=p, effects=[], minutes=15, ok=True, note="book")
            for p in [{"kind": "spend_time", "activity": "study"}, {"kind": "plan"}]
        ]
        record = {"before": {"cash": 0}, "after": {"cash": 0}, "actions": actions}
        self.assertTrue(evidence(case, record, "stock")["passed"])
        actions[1]["ok"] = False
        self.assertFalse(evidence(case, record, "stock")["passed"])

    def test_no_missing_receipts(self):
        with self.assertRaises(ValueError):
            weekly(
                [
                    [0, 2, "reflected", 1, '{"id":1,"reason":"weekly","intents":["wish"]}'],
                    [
                        1,
                        2,
                        "action_resolved",
                        1,
                        '{"type":"action_resolved","id":1,"intent":"not mine"}',
                    ],
                ]
            )


if __name__ == "__main__":
    unittest.main()
