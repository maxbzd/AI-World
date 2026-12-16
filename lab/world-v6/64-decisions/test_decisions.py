"""Unit doubles for failures. No model or world evidence is fabricated here."""

import json
import unittest
from collections import Counter

import bench
import compare
import ledger
import moves
import scenes
import score


def view(**changes):
    v = dict(age=33, job="teacher", pay=True, cash=2500, energy=75, mood=62,
             fitness=68, skill=66, brief="No pressing task.", contact=True, family=False,
             date="2019-01-01", busy=False, id=1)
    return v | changes


def stub(text, complete=True):
    return lambda *_: dict(text=text, complete=complete, index=0)


def row(seq, minute, event, who=1, **kw):
    payload = dict(type=event, id=who, **kw)
    return [seq, minute, event, who, json.dumps(payload)]


def reflection(**kw):
    args = dict(reason="weekly", intents=["Мой выбор: work"], source="lab49-D") | kw
    return row(7, 1, "reflected", **args)


def primitive(activity="work_extra", value=1000, ok=True):
    return dict(ok=ok, primitive=dict(kind="spend_time", activity=activity),
                minutes=90, effects=[[1, dict(type="cash", amount=value)]], note="example")


def receipt(**kw):
    args = dict(intent="Мой выбор: work", actions=[primitive()]) | kw
    return row(8, 1, "action_resolved", **args)


class Controller(unittest.TestCase):
    def test_split(self):
        all_cases = list(scenes.main_set())
        self.assertEqual(len(all_cases), 90)
        self.assertEqual(len({c.card["brief"] for c in all_cases[:60]}), 60)
        self.assertEqual(len({c.seed for c in all_cases}), 75)
        self.assertEqual(set(c.motive for c in all_cases[:60]), set(moves.MOTIVES))
        self.assertTrue(all(len(c.card["brief"]) <= 220 for c in all_cases))
        other = set(c.seed for c in (*scenes.pilot(), *scenes.owner()))
        self.assertTrue(other.isdisjoint(c.seed for c in all_cases))
        for left, right in zip(all_cases[60::2], all_cases[61::2]):
            self.assertEqual(left.seed, right.seed)
            self.assertEqual(sum(left.card[k] != right.card[k] for k in left.card), 1)
            self.assertFalse(set(left.accepts) & set(right.accepts))

    def test_shuffles(self):
        fields = list(bench.series("cards"))
        for l, r in zip(fields[60::2], fields[61::2]):
            self.assertEqual(l[0], r[0])
        orders = Counter()
        for slot, *_ in fields:
            for arm in "UK":
                front = moves.ranking(view(pay=False), slot, arm)
                back = moves.ranking(view(pay=False), slot, arm + "-")
                self.assertEqual(front[1], back[1])
                self.assertEqual(front[2], back[2][::-1])
                orders[front[2][0]] += 1
        self.assertGreater(len(orders), 6)

    def test_unavailable(self):
        for edit, forbidden in [({"pay": False}, "work"), ({"job": None}, "work"),
                                ({"contact": False}, "message")]:
            v = view(**edit)
            u = moves.ranking(v, 0, "U")
            k = moves.ranking(v, 0, "K")
            self.assertIn(forbidden, u[1])
            self.assertNotIn(forbidden, k[1])
            self.assertNotIn(forbidden + "=", k[0])
            self.assertEqual([x for x in u[2] if x != forbidden], k[2])
            blocked = moves.decision("U", v, 0, True, stub(forbidden))
            self.assertTrue(blocked["parsed"])
            self.assertFalse(blocked["accepted"])
            self.assertNotEqual(blocked["code"], forbidden)

    def test_decline_is_not_failed_inference(self):
        for arm, text in [("G", "say no | study"), ("K", "decline"), ("U", "decline")]:
            c = moves.decision(arm, view(cash=2), 0, False, stub(text))
            self.assertTrue(c["accepted"])
            self.assertEqual((c["code"], c["by"]), ("decline", arm))

    def test_no_salvage(self):
        for raw, done in [("", True), ("sleep|", True), ("work|rest|study", True),
                          ("work|rest", False), ("work+rest|study", True),
                          ("unknown|work", True), ("work paid 500|rest", True)]:
            c = moves.decision("G", view(cash=1), 0, False, stub(raw, done))
            self.assertEqual((c["by"], c["code"]), ("rule", "work"))
            self.assertFalse(c["accepted"])
            self.assertFalse(c["parsed"])

    def test_no_future(self):
        v = view()
        extra = view(id=6868, future="CANARY", target="CANARY", seed=9527,
                     hidden_contact="CANARY", next_job="CANARY")
        self.assertEqual(moves.ranking(v, 1, "K"), moves.ranking(extra, 1, "K"))
        self.assertEqual(moves.prompt(v, moves.GENERATE), moves.prompt(extra, moves.GENERATE))
        self.assertNotIn("CANARY", moves.prompt(extra, moves.GENERATE))

    def test_busy_outside_gate(self):
        for arm in ("G", "U", "K", "R", "A"):
            c = moves.decision(arm, view(busy=True, cash=1), 0, False, None)
            self.assertNotIn("call", c)
            self.assertEqual(c["by"], "stock")

    def test_no_rule_veto_for_legal_but_wrong_choice(self):
        c = moves.decision("K", view(cash=1), 0, False, stub("sleep"))
        self.assertEqual((c["by"], c["code"]), ("K", "sleep"))

    def test_server_error_not_a_rule(self):
        def broken(*_):
            raise TimeoutError()
        with self.assertRaises(TimeoutError):
            moves.decision("K", view(cash=1), 0, True, broken)


class Ledger(unittest.TestCase):
    def setUp(self):
        self.choice = moves.decision("K", view(cash=1), 0, False, stub("work"))

    def test_clamped_stats_are_not_a_world_gain(self):
        v = view(energy=100, mood=100)
        c = moves.decision("U", v, 0, True, stub("sleep"))
        a = dict(ok=True, minutes=120, primitive=dict(kind="spend_time", activity="sleep"),
                 effects=[[1, dict(type="stat", stat="energy", d=16)],
                          [1, dict(type="stat", stat="mood", d=1)]], note="sleep")
        item = ledger.settle(c, [a], "Мой выбор: sleep", "lab49-C")
        self.assertTrue(item["executed"])
        self.assertFalse(item["changed"])

    def test_weekly_rhythm_not_awarded_to_model(self):
        c = moves.decision("K", view(mood=29, energy=100), 0, False, stub("rest"))
        rhythm = row(6, 1, "effects", cause="Ритм недели", effects=[
            [1, dict(type="stat", stat="mood", d=71)]])
        rest = dict(ok=True, minutes=60, primitive=dict(kind="spend_time", activity="relax"),
                    effects=[[1, dict(type="stat", stat="mood", d=1.5)]], note="rest")
        item, = ledger.weekly([rhythm, reflection(intents=["Мой выбор: rest"]),
                               receipt(intent="Мой выбор: rest", actions=[rest])], [c])
        self.assertFalse(item["benefit"] or item["changed"])

    def test_stock_leisure_sleep_is_sleep(self):
        c = moves.decision("A", view(), 0, False, None)
        nap = dict(ok=True, minutes=90, effects=[], note="nap",
                   primitive=dict(kind="leisure", activity="sleep"))
        item = ledger.settle(c, [nap], "nap", "mock-v1")
        self.assertEqual(item["first"], "sleep")

    def test_serialize_f32_not_fuzzy_cents(self):
        self.assertTrue(ledger.same_record([{"d": 0.4}], [{"d": 0.4000000059604645}]))
        self.assertFalse(ledger.same_record([{"d": 0.4}], [{"d": 0.40000001}]))
        self.assertFalse(ledger.same_record([{"amount": 100000000}], [{"amount": 100000001}]))
        self.assertFalse(ledger.same_record([1], [True]))
        self.assertFalse(ledger.same_record([1], [1, 2]))

    def test_credited_receipt(self):
        result, = ledger.weekly([reflection(), receipt()], [self.choice])
        self.assertEqual((result["reflect"], result["event"], result["benefit"]), (7, 8, ["income"]))

    def test_wrong_or_missing_receipt(self):
        for rows in [[reflection()], [reflection(), receipt(who=2)],
                     [reflection(), receipt(intent="later")],
                     [reflection(source="mock-v1"), receipt()],
                     [reflection(), receipt(actions=[primitive(value=0)])],
                     [reflection(), receipt(actions=[primitive("sleep")])]]:
            with self.assertRaises(ValueError):
                ledger.weekly(rows, [self.choice])
        with self.assertRaises(ValueError):
            ledger.weekly([reflection(), receipt()], [])
        with self.assertRaises(ValueError):
            ledger.weekly([reflection(), receipt()], [self.choice, self.choice])

    def test_wrong_date(self):
        wrong = dict(self.choice, view=view(date="2019-01-02"))
        with self.assertRaises(ValueError):
            ledger.weekly([reflection(), receipt()], [wrong])

    def test_decline_not_later_routine(self):
        decline = moves.decision("K", view(cash=1), 0, False, stub("decline"))
        result, = ledger.weekly([reflection(intents=[]), receipt(intent="routine")], [decline])
        self.assertIsNone(result["event"])
        self.assertFalse(result["executed"] or result["benefit"] or result["changed"])

    def test_rejected_action_no_credit(self):
        result, = ledger.weekly([reflection(), receipt(actions=[primitive(ok=False)])], [self.choice])
        self.assertTrue(result["attempt"])
        self.assertFalse(result["executed"] or result["benefit"] or result["changed"])

    def test_income_for_explicit_unemployment_without_changing_fork(self):
        # A / 64602 / resident 3: receipt 146 is a real paid job, not just an application.
        v = view(job="unemployed", pay=False, cash=2669.34, skill=22.25)
        self.assertNotIn("work", moves.allowed(v))
        state = ledger.deltas([dict(effects=[[1, dict(type="employ", wage_minor=100)]])], 1)
        self.assertEqual(ledger.benefit(v, state), ["income"])
        self.assertFalse(ledger.benefit(v | dict(job="artist"), state))
        self.assertFalse(ledger.benefit(v | dict(cash=5000), state))
        self.assertFalse(ledger.benefit(v, state | dict(job=False)))

    def test_original_unemployment_gate_reproducer(self):
        # Upstream #49 remains the exact control. Do not fix its treatment in only one arm.
        v = view(job="unemployed", pay=False, cash=3018.22)
        self.assertIsNone(moves.fork(v))
        self.assertEqual(moves.fork(v | dict(job=None)), ("search",))

    def test_no_credit_for_other_actors(self):
        delta = ledger.deltas([primitive()], 2)
        self.assertFalse(ledger.benefit(view(cash=5), delta))

    def test_below_threshold_and_learning_gain(self):
        a = dict(effects=[[1, dict(type="life", record=dict(
            change="session", entry=dict(activity="book", change=0.5)))]])
        self.assertFalse(ledger.benefit(view(skill=25), ledger.deltas([a], 1)))
        self.assertEqual(ledger.benefit(view(skill=24), ledger.deltas([a], 1)), ["learning"])
        a["effects"][0][1]["record"]["entry"]["change"] = -1
        self.assertFalse(ledger.benefit(view(skill=24), ledger.deltas([a], 1)))

    def test_benefit_of_rule_never_attributed_to_model(self):
        c = moves.decision("G", view(cash=1), 0, False, stub("??? | sleep"))
        item, = ledger.weekly([reflection(source="lab49-E"), receipt()], [c])
        out = score.funnel([item], [dict(input=3, output=1, complete=True, seconds=0.1)])
        self.assertEqual((out["accepted"], out["useful"], out["fallback_useful"]), (0, 0, 1))
        cards = {"S01": dict(item, label="work", passed=True)}
        self.assertEqual(score.paired(cards, True)["single"], 1)
        self.assertEqual(score.paired(cards, False)["single"], 0)

    def test_no_spurious_repeats(self):
        def step(who, week, code="sleep"):
            return dict(view=view(id=who), week=week, first=code)
        trace = [step(1, 0), step(2, 1), step(1, 2), step(2, 2, "work"),
                 step(1, 3), step(2, 3)]
        self.assertEqual(score.repeated(dict(choices=trace)), 1)


class Selection(unittest.TestCase):
    def setUp(self):
        self.cards = dict(R=dict(direct=dict(single=10, pairs=1)),
                          K=dict(direct=dict(single=16, pairs=1), flips=9,
                                 with_backup=dict(single=60, pairs=15)))
        self.weeks = dict(R=dict(applied_useful=30, repeats=2),
                          K=dict(applied_useful=31, repeats=2, wins=6))

    def test_boundary(self):
        self.assertTrue(compare.gates("K", self.cards, self.weeks)["passes"])
        self.cards["K"]["flips"] = 10
        self.assertFalse(compare.gates("K", self.cards, self.weeks)["passes"])

    def test_do_not_deploy_for_backup(self):
        self.cards["K"]["direct"]["single"] = 15
        self.assertFalse(compare.gates("K", self.cards, self.weeks)["passes"])

    def test_strict_paired_worlds(self):
        for key, value in [("wins", 5), ("repeats", 3), ("applied_useful", 30)]:
            weeks = self.weeks | {"K": self.weeks["K"] | {key: value}}
            self.assertFalse(compare.gates("K", self.cards, weeks)["passes"])

    def test_no_pilot_pooling(self):
        with self.assertRaises(ValueError):
            compare.checked({"meta": {"split": "pilot"}}, "cards")


class Tape(unittest.TestCase):
    def test_replay(self):
        calls = bench.Calls(stub("sleep"))
        calls("A", ["sleep", "work"])
        replay = bench.Calls(tape=calls.rows)
        with self.assertRaises(ValueError):
            replay.finish()
        with self.assertRaises(ValueError):
            replay("A", ["work", "sleep"])
        self.assertEqual(replay("A", ["sleep", "work"])["text"], "sleep")
        replay.finish()
        with self.assertRaises(ValueError):
            replay("B", [])

    def test_hash_excludes_only_times(self):
        base = dict(wall_s=1, choices=[dict(decision_s=0.4)], journal="a", state="b")
        self.assertEqual(bench.stable(base), bench.stable(base | dict(wall_s=2)))
        self.assertNotEqual(bench.stable(base), bench.stable(base | dict(journal="c")))

    def test_incomplete_classification_does_not_break_export(self):
        calls = [dict(seconds=0.1, input=1, output=1, complete=False)] * 2
        trials = [dict(arm="G", name=str(i), target="learning",
                       motive=dict(call=i, prediction=prediction), accepts=["study"],
                       choices=[dict(by="stock", accepted=False, options=[], legal=[],
                                     label="rest", passed=False)])
                  for i, prediction in enumerate([None, "learning"])]
        result = score.cards(trials, calls)
        self.assertIn("unparsed", bench.encode(result))

    def test_missing_world_stops(self):
        data = dict(meta=dict(split="weeks", source="control"), trials=[], calls=[],
                    outcome=bench.digest([[], []]))
        with self.assertRaises(ValueError):
            score.panel(data)


if __name__ == "__main__":
    unittest.main()
