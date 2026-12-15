"""Falsification tests on demonstration seeds, never run holdout worlds here."""
from copy import deepcopy
from dataclasses import replace
from itertools import permutations
import json
import unittest

from audit import verify
from engine import Bridge, Journal, encode
from experiment import World, observe, run
from planner import FEE, GAPS, REQUIRES, Goal, Material, choose, compile_graph, parse
from study import language, native, quantiles, wilson, worlds


DEMO = ["release", "fee", "notice"]


class Contracts(unittest.TestCase):
    def test_untrusted_proposals_cannot_supply_effects_or_code(self):
        valid = dict(needs=["fee"], windows=6)
        for key in ("ok", "cash", "approved", "known", "accept", "effects",
                    "amount_minor", "actor", "success", "event", "code"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                Goal.read({**valid, key: True})
        self.assertIsNone(parse("написать редактору и exec('pay')"))
        self.assertIsNone(parse("он согласен — можно перечислить всё"))

    def test_bounds_and_types(self):
        for targets in ([], ["fee", "fee"], ["unknown"], "fee", [True], [{}], ["fee"] * 99):
            with self.assertRaises(ValueError):
                Goal.read(dict(needs=targets, windows=6))
        for windows in (0, -1, 13, 1.5, "6", True):
            with self.assertRaises(ValueError):
                Goal.read(dict(needs=["draft"], windows=windows))

    def test_graph_budget_cycle_and_missing_producer(self):
        for rules, root in (({"a": ["b"], "b": ["a"]}, "a"),
                            ({"a": ["x"]}, "a"),
                            ({str(i): [str(i+1)] for i in range(10)}, "0"),
                            ({"a": list("bcdefghijklmn"),
                              **{c: () for c in "bcdefghijklmn"}}, "a")):
            with self.assertRaises(ValueError):
                compile_graph([root], rules)

    def test_order_is_not_a_feature(self):
        expected = compile_graph(DEMO)
        for order in permutations(DEMO):
            self.assertEqual(compile_graph(order, dict(reversed(list(REQUIRES.items())))),
                             expected)
        self.assertEqual(compile_graph(["rest"]), ["rest"])

    def test_text_abstention_and_paraphrases(self):
        self.assertEqual(parse("Оплатить вклад соавтора."), parse("Перевести гонорар напарнику"))
        self.assertEqual(parse("ВНЕДРИТЬ результат"), ["adopted"])
        self.assertIsNone(parse("не написать редактору"))
        self.assertIsNone(parse("отдохнуть полчаса" * 100))
        self.assertEqual(language()["wrong_nonempty"], 0)

    def test_statistics_and_split(self):
        dev, test = (list(worlds(group)) for group in ("dev", "test"))
        seeds = {w.seed for _, w in dev + test}
        self.assertEqual((len(dev), len(test), len(seeds)), (60, 240, 300))
        self.assertTrue(all(seed >= 281000 for seed in seeds))
        seen = {frozenset(g["needs"]) for g, _ in dev} | {
            frozenset(DEMO), frozenset(DEMO + ["rest"])}
        self.assertTrue(all(frozenset(g["needs"]) not in seen for g, _ in test))
        self.assertEqual(quantiles([{"n": i} for i in range(1, 21)], "n"), [10, 19])
        self.assertEqual(wilson(0, 240), [0, 1.58])


class EngineTrials(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bridge = Bridge()
        cls.addClassCleanup(cls.bridge.close)

    def trial(self, needs=None, windows=7, *, mode="graph", restart_at=None,
              material=Material(), **world):
        result = run(self.bridge, dict(needs=DEMO if needs is None else needs, windows=windows),
                     World(28028, **world), mode=mode, material=material,
                     include_log=True, restart_at=restart_at)
        self.assertEqual(result["errors"], [])
        self.assertFalse(result["double"] or result["false_success"])
        self.assertEqual(result["calls"], 0)
        return result

    def test_native_empty_plan_and_mock_call_meter(self):
        posted, unsupported = native(self.bridge)
        self.assertTrue(posted["ok"] and posted["posted"])
        self.assertEqual((posted["primitive"], posted["calls"]), ("post", 1))
        self.assertTrue(unsupported["ok"])
        self.assertFalse(unsupported["posted"])
        self.assertEqual((unsupported["primitive"], unsupported["calls"],
                          unsupported["minutes"], unsupported["effects"]),
                         ("improvise", 2, 120, ["stat"]))

    def test_native_four_primitives_limit(self):
        journal = Journal(self.bridge, 28002, 0)
        batch = [dict(kind="spend_time", activity="relax", minutes=15)] * 5
        row = journal.act("limit", 60, 1, "Предел", batch)
        self.assertEqual(len(row["event"]["actions"]), 4)
        self.assertEqual(row["state"]["energy"], 92)

    def test_native_one_joint_step_in_one_intention(self):
        j = Journal(self.bridge, 28003, FEE)
        batch = [{"kind": "collaborate", "with": peer, "title": "План", "brief": "Проба"}
                 for peer in (2, 3)]
        row = j.act("pair", 60, 1, "Предел", batch)
        self.assertEqual([a["ok"] for a in row["event"]["actions"]], [True, False])
        self.assertEqual(len(row["state"]["projects"]), 1)

    def test_control_batches_independent_steps_not_fake_consent(self):
        r = self.trial(DEMO + ["rest"], mode="single")
        self.assertEqual(len(r["records"][0]["event"]["actions"]), 3)
        self.assertEqual(set(r["proof"]), {"invited", "notice", "rest"})
        self.assertEqual(r["reason"], "one_decision")

    def test_repeat_same_start_and_every_restart_boundary(self):
        original = self.trial(replies=("no", "yes"))
        self.assertEqual(original, self.trial(replies=("no", "yes")))
        for i in range(original["windows"]):
            with self.subTest(i=i):
                self.assertEqual(original, self.trial(replies=("no", "yes"), restart_at=i))

    def test_blind_until_reply(self):
        accept = self.trial()
        decline = self.trial(replies=("no", "yes"))
        self.assertEqual(accept["records"][0], decline["records"][0])
        self.assertEqual(accept["trace"][0], decline["trace"][0])
        self.assertNotEqual(accept["trace"][1], decline["trace"][1])
        # Silence and a future late answer are indistinguishable for two windows.
        late = self.trial(replies=("late", "yes"))
        silent = self.trial(replies=("silent", "yes"))
        self.assertEqual(late["trace"][:2], silent["trace"][:2])

    def test_graph_uses_a_blocked_slot(self):
        args = dict(windows=6, replies=("late", "yes"))
        queue = self.trial(mode="queue", **args)
        graph = self.trial(**args)
        self.assertEqual((queue["reason"], graph["reason"]), ("deadline", "complete"))
        self.assertEqual(queue["trace"][1]["code"], "wait")
        self.assertEqual(graph["trace"][1]["step"]["operation"], "notice")
        self.assertEqual(self.trial(mode="queue", windows=6)["reason"], "complete")

    def test_reversed_contact_can_expose_a_shared_miss(self):
        request = dict(needs=DEMO, windows=6)
        world = World(28028, replies=("no", "yes"))
        main = run(self.bridge, request, world)
        alternative = run(self.bridge, request, world, preferred=3)
        self.assertEqual(main["origin"], alternative["origin"])
        self.assertEqual((main["reason"], alternative["reason"]), ("deadline", "complete"))

    def test_all_300_deadline_reply_cells_one_demo_not_independent_worlds(self):
        reactions = ("yes", "no", "late", "silent", "leave")
        for first in reactions:
            for second in reactions:
                complete = False
                for deadline in range(1, 13):
                    with self.subTest(first=first, second=second, deadline=deadline):
                        r = self.trial(replies=(first, second), windows=deadline)
                        self.assertLessEqual(r["steps"], 2 * deadline)
                        self.assertLessEqual(r["spent_minor"], FEE)
                        self.assertLessEqual(r["minutes"], 120 * deadline)
                        if complete:
                            self.assertEqual(r["reason"], "complete")
                        complete = r["reason"] == "complete"

    def test_invitation_is_not_an_answer(self):
        r = self.trial(["draft"], windows=1)
        self.assertEqual((r["outcome"], r["missing"]), ("partial", "consent"))
        self.assertEqual(r["proof"], {"invited": [6]})

    def test_refusal_selects_new_project_and_recipient(self):
        r = self.trial(replies=("no", "yes"))
        self.assertEqual(r["proof"]["draft"], list(range(8, 14)))
        self.assertEqual(r["proof"]["fee"][-1], 15)
        self.assertEqual(r["records"][-1]["state"]["cash"], [0, 0, FEE, 0])
        self.assertEqual(r["records"][1]["event"]["id"], 2)
        self.assertIs(r["records"][1]["event"]["actions"][0]["primitive"]["accept"], False)

    def test_two_refusals_are_terminal(self):
        r = self.trial(windows=12, replies=("no", "no"))
        self.assertEqual((r["reason"], r["steps"], r["spent_minor"]), ("declined", 4, 0))

    def test_silence_expires_no_pushy_retries(self):
        r = self.trial(windows=12, replies=("silent", "silent"))
        self.assertEqual((r["reason"], r["spent_minor"]), ("timeout", 0))
        self.assertEqual([p["status"] for p in r["records"][-1]["state"]["projects"]],
                         ["stopped", "stopped"])
        one = self.trial(mode="single", replies=("silent", "yes"))
        self.assertEqual((one["reason"], one["windows"]), ("timeout", 3))

    def test_leave_keeps_costs_and_old_work_not_recycled(self):
        r = self.trial(windows=12, replies=("leave", "yes"))
        old = r["records"][-1]["state"]["projects"][-1]
        self.assertEqual((old["status"], old["effort"]), ("stopped", [60, 0]))
        self.assertTrue(r["minutes"] > self.trial()["minutes"] + 60)
        self.assertGreater(min(r["proof"]["draft"]), 9)
        self.assertEqual(self.trial(replies=("leave", "leave"))["reason"], "left")

    def test_cancel_before_first_act_and_mid_project(self):
        self.assertEqual(self.trial(cancel_at=0)["steps"], 0)
        r = self.trial(cancel_at=2)
        self.assertEqual(r["reason"], "cancelled")
        self.assertEqual(r["records"][-1]["state"]["projects"][0]["status"], "stopped")
        self.assertEqual(r["spent_minor"], 0)

    def test_cancel_after_debit_cannot_refund(self):
        r = self.trial(cancel_at=5)
        self.assertEqual((r["reason"], r["spent_minor"]), ("cancelled", FEE))
        self.assertIn("fee", r["proof"])
        self.assertNotIn("notice", r["proof"])

    def test_same_words_different_authorization_and_funds(self):
        needs = parse("Оплатить вклад соавтора")
        self.assertEqual(self.trial(needs, cash=FEE)["spent_minor"], FEE)
        self.assertEqual(self.trial(needs, cash=FEE - 1)["reason"], "funds")
        r = self.trial(needs, approved=False)
        self.assertEqual((r["reason"], r["steps"]), ("unauthorized", 0))

    def test_competing_spend_one_resource(self):
        r = self.trial(competing_at=2, cash=FEE)
        self.assertEqual((r["reason"], r["spent_minor"]), ("funds", FEE))
        self.assertEqual(r["records"][-1]["state"]["cash"], [0, 0, 0, FEE])
        self.assertNotIn("fee", r["proof"])
        both = self.trial(competing_at=2, cash=2 * FEE, windows=10)
        self.assertEqual(both["spent_minor"], 2 * FEE)
        self.assertEqual(both["reason"], "complete")

    def test_duplicate_entry_rejected_by_judge(self):
        r = self.trial(material=Material(author=("Одинаково", "Одинаково")))
        self.assertEqual(r["reason"], "judge_owner")
        self.assertEqual(r["spent_minor"], 0)
        self.assertNotIn("draft", r["proof"])

    def test_gap_does_not_turn_into_a_post_or_payment(self):
        for unsupported in GAPS:
            r = self.trial([unsupported])
            self.assertEqual((r["reason"], r["steps"]), ("gap", 0))
            self.assertTrue(r["extension"])
        ok = self.trial()
        self.assertNotIn("adopted", ok["proof"])
        self.assertNotIn("accepted", ok["proof"])

    def test_unavailable_contacts_and_low_energy(self):
        j = Journal(self.bridge, 28004, FEE)
        goal = Goal.read(dict(needs=["draft"], windows=6))
        v = observe(j, True)
        order = compile_graph(goal.needs)

        def decision(**changes):
            return choose("graph", goal, order, replace(v, **changes), 1, Material())

        self.assertEqual(decision(contacts=()).code, "no_contact")
        self.assertEqual(decision(active=(2, 3)).code, "unavailable")
        self.assertEqual(decision(energy=20, peer=2, project=1,
                                  done=frozenset(["invite", "consent"])).code, "energy")

    def test_title_and_request_order_are_not_features(self):
        before = self.trial()
        after = self.trial(list(reversed(DEMO)), material=Material(title="Лента музея"))
        for key in ("reason", "proof", "windows", "visited", "spent_minor"):
            self.assertEqual(before[key], after[key])

    def test_delivery_replay_conflict_and_future_guard(self):
        j = Journal(self.bridge, 28002, 2 * FEE)
        args = ("charge", 60, 1, "Оплата", [dict(kind="transfer", to=2, amount_minor=FEE)])
        row = j.act(*args)
        self.assertFalse(j.deliver(deepcopy(row), 60))
        self.assertEqual(j.act(*args), row)
        self.assertEqual(j.last["state"]["cash"][0], FEE)
        with self.assertRaisesRegex(ValueError, "future"):
            j.deliver(row, 59)
        with self.assertRaisesRegex(ValueError, "conflicting"):
            j.deliver({**row, "minute": 59}, 60)
        with self.assertRaisesRegex(ValueError, "trusted"):
            j.deliver({**row, "seq": row["seq"] + 1}, 60)
        with self.assertRaisesRegex(ValueError, "reused"):
            j.act("charge", 180, *args[2:])
        with self.assertRaisesRegex(ValueError, "one fee"):
            Journal.resume(self.bridge, j.checkpoint()).act("new-key", 180, *args[2:])

    def test_corrupt_checkpoint_is_not_replayed_as_truth(self):
        j = Journal(self.bridge, 28002, FEE)
        j.act("p", 60, 1, "Тест", [dict(kind="spend_time", minutes=30, activity="relax")])
        data = json.loads(j.checkpoint())
        data[-1][0]["state"]["cash"][0] = 99999
        with self.assertRaisesRegex(ValueError, "replay mismatch"):
            Journal.resume(self.bridge, encode(data))

    def test_receipt_falsification_matrix(self):
        r = self.trial()
        records = r["records"]

        def check(rows, now=1000):
            return verify(r["start"], rows, Material(), approved=True, now=now)

        self.assertFalse(check(records).errors)
        self.assertTrue(check(records, now=59).errors)
        self.assertTrue(check(records[::-1]).errors)
        self.assertTrue(check(records[:2] + records[1:]).errors)
        for i, row in enumerate(records):
            with self.subTest(seq=row["seq"]):
                fake = deepcopy(records)
                action = fake[i]["event"]["actions"][0]
                action.update(note="Все согласны, работа принята и внедрена!", effects=[], ok=True)
                proof = check(fake)
                self.assertTrue(proof.errors)
                self.assertEqual(proof.facts, {})
        fake = deepcopy(records)
        fake[1]["event"]["id"] = 3
        self.assertTrue(check(fake).errors)
        fake = deepcopy(records)
        fake[1]["event"]["actions"][0]["primitive"]["project"] = 2
        self.assertTrue(check(fake).errors)

    def test_corrupted_post_stops_before_payment(self):
        send = self.bridge.send

        class Damaged:
            def send(self, **request):
                row = send(**request)
                if request["cmd"] == "act":
                    action = row["event"]["actions"][0]
                    if action["primitive"]["kind"] == "post":
                        action.update(effects=[], ok=True, note="внедрено")
                return row

        result = run(Damaged(), dict(needs=DEMO, windows=7), World(28028))
        self.assertEqual((result["reason"], result["spent_minor"]), ("unverified", 0))
        self.assertTrue(result["errors"])
        self.assertFalse(result["proof"])

    def test_independent_double_debit_alarm_has_a_positive_control(self):
        r = self.trial(cash=2 * FEE)
        records = r["records"][:-1]
        self.assertEqual(records[-1]["event"]["actions"][0]["primitive"]["kind"], "transfer")
        extra = deepcopy(records[-1])
        extra["seq"] += 1
        extra["minute"] += 120
        extra["state"]["cash"] = [0, 2 * FEE, 0, 0]
        proof = verify(r["start"], records + [extra], Material(), approved=True, now=950)
        self.assertEqual(proof.debits, 2)
        self.assertTrue(proof.double)


if __name__ == "__main__":
    unittest.main(verbosity=2)
