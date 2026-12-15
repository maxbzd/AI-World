"""Negative controls and engine-to-ledger boundary tests (development worlds only)."""
from collections import Counter
from copy import deepcopy
import json
from unittest import TestCase

from engine import worlds
from followup import HOLDOUTS, compare_arms, learning_offers, summarize
from ledger import DAY, YEAR, audit, family, fingerprint, unique
from practice import ARMS, GRANT, Journal, Offer, adult, check, choose, execute, run
from study import CASES, SPLIT, measure, one


def settled(w):
    return [r["payload"] for r in w["events"] if r["t"] == w["at"]]


def people(w):
    return w["after"]["people"]


def setUpModule():
    global cases, cohort, repeats, replay_cases
    starts = [(1, name) for name in CASES] + [(i, "cohort") for i in SPLIT["dev"]]
    samples = worlds(starts)
    cases = {w["case"]: w for w in samples[:len(CASES)]}
    cohort = samples[len(CASES):]
    repeats = [one(w)[1] for w in cohort]
    replay_cases = {w["case"]: w for w in worlds(
        [(1, name) for name in ("remainders", "partner", "endowed_heir", "none", "tiny")],
        replay=True,
    )}


class EngineTests(TestCase):
    def test_each_asset_audits_and_engine_AA(self):
        self.assertEqual(cases["cohort"], cohort[0])
        for w in cases.values():
            with self.subTest(case=w["case"]):
                audit(w)

    def test_lineage_born_and_delta(self):
        graph = family(cohort[0]["events"])
        self.assertEqual([i for i, p in graph.items() if p["father"] == 1], [3, 4, 5, 6, 7])
        self.assertTrue(graph[2]["alive"])
        self.assertFalse(graph[1]["alive"])
        self.assertFalse(graph[7]["alive"])
        self.assertIsNone(graph[8]["father"])

    def test_step_is_not_parent(self):
        w = cases["step"]
        self.assertEqual(w["before"]["people"]["1"]["partner"], 8)
        self.assertEqual(w["after"]["company"]["owner"], 8)
        self.assertEqual(people(w)["3"]["mother"], 2)
        self.assertEqual(people(w)["3"]["father"], 1)

    def test_absent_parent(self):
        w = cases["absent"]
        self.assertIsNone(people(w)["4"]["mother"])
        self.assertFalse(any(r["access"] for r in run(w, "parent")["decisions"].values()))

    def test_money_not_ownership_or_ability(self):
        w = cases["remainders"]
        self.assertEqual([e["type"] for e in settled(w)], ["died", "estate", "bequest"])
        self.assertEqual(w["after"]["company"]["owner"], 3)
        self.assertEqual(w["after"]["company"]["cash"], 15001)
        self.assertEqual([people(w)[k]["cash"] for k in "34567"], [5000] * 4 + [0])
        self.assertEqual(people(w)["3"]["properties"], [[1, 200000, None], [2, 600000, None]])
        self.assertEqual(people(w)["3"]["vehicles"], [[3, 60000, None]])
        self.assertFalse(people(w)["3"]["owns"])
        self.assertEqual(people(w)["3"]["skill"], 0)
        self.assertIsNone(people(w)["3"]["profession"])
        self.assertEqual(audit(w)["remainder"], 3)

    def test_partner_precedes_adult_children(self):
        w = cases["partner"]
        self.assertEqual(w["after"]["company"]["owner"], 2)
        self.assertEqual(people(w)["2"]["cash"], 10001)
        self.assertEqual(people(w)["3"]["cash"], 2500)
        self.assertEqual(settled(w)[2]["to"], 2)
        self.assertEqual(audit(w)["remainder"], 2)

    def test_only_minors_receive_cash_not_home_or_company(self):
        w = cases["minor"]
        self.assertEqual([e["type"] for e in settled(w)], ["died", "estate"])
        self.assertFalse(w["after"]["company"]["open"])
        self.assertGreater(people(w)["4"]["cash"], 0)
        self.assertTrue(people(w)["1"]["owns"])

    def test_no_heir_and_rounding_on_closure(self):
        w = cases["none"]
        self.assertEqual(len(settled(w)), 1)
        self.assertEqual(people(w)["8"]["cash"], 7501)
        self.assertIsNone(people(w)["2"]["employer"])
        self.assertEqual(audit(w)["closing_rounding"], 1)
        self.assertFalse(w["after"]["company"]["open"])
        with self.assertRaisesRegex(ValueError, "adult denominator"):
            measure(w, run(w, "control"))

    def test_ascendant_no_company(self):
        w = cases["ascendant"]
        self.assertEqual(settled(w)[2]["to"], 8)
        self.assertEqual(settled(w)[1]["transfers"], [[8, 44559]])
        self.assertFalse(w["after"]["company"]["open"])

    def test_closed_is_not_reopened(self):
        w = cases["closed"]
        self.assertFalse(w["before"]["company"]["open"])
        self.assertEqual(w["before"]["company"], w["after"]["company"])

    def test_nonpositive_estate_does_not_clear_debt(self):
        w = cases["debt"]
        self.assertEqual([e["type"] for e in settled(w)], ["died", "bequest"])
        self.assertEqual(people(w)["1"]["debt"], 12000)
        self.assertIsNone(people(w)["3"]["vehicles"][0][2])

    def test_overdraft_not_subtracted(self):
        self.assertEqual(audit(cases["overdraft"])["overdraft_clipped"], 2000)

    def test_duplicate_receipt_engine_vs_guard(self):
        w = deepcopy(cases["remainders"])
        original = audit(w)
        self.assertEqual(original["raw_replay_extra"], 20000)
        w["events"].append(deepcopy(w["events"][-2]))
        self.assertEqual(audit(w), original)
        w["events"][-1]["payload"]["transfers"][0][1] += 1
        with self.assertRaisesRegex(ValueError, "conflicting"):
            audit(w)

    def test_semantic_duplicate_new_id_and_gap_fail(self):
        w = deepcopy(cohort[0])
        row = deepcopy(w["events"][-2])
        row["seq"] += 2
        w["events"].append(row)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            audit(w)
        del w["events"][2]
        with self.assertRaisesRegex(ValueError, "gap"):
            audit(w)

    def test_dead_owner_rejected(self):
        w = deepcopy(cohort[0])
        w["after"]["company"]["owner"] = 1
        with self.assertRaisesRegex(ValueError, "owner"):
            audit(w)

    def test_balanced_but_wrong_recipient(self):
        w = deepcopy(cohort[0])
        people(w)["3"]["cash"] -= 1
        people(w)["4"]["cash"] += 1
        with self.assertRaisesRegex(ValueError, "cash mismatch"):
            audit(w)

    def test_exact_zero_estate_retains_stocks(self):
        w = cases["zero_net"]
        a = audit(w)
        self.assertEqual([e["type"] for e in settled(w)], ["died", "bequest"])
        self.assertEqual([a["post"][k] for k in ("cash", "deposit", "debt")], [9000, 3000, 12000])
        self.assertEqual(a["cleared_principal"], 0)

    def test_one_kopiyka_still_emits_zero_transfers(self):
        w = cases["tiny"]
        a = audit(w)
        self.assertEqual({i: v for i, v in settled(w)[1]["transfers"]},
                         {3: 0, 4: 0, 5: 0, 6: 0})
        self.assertEqual((a["distributed"], a["cleared_principal"], a["remainder"]),
                         (0, 12000, 1))
        self.assertEqual(a["post"]["cash"], 0)

    def test_negative_company_closure_is_not_payout(self):
        w = cases["negative_firm"]
        a = audit(w)
        self.assertEqual(a["pre"]["company"], -15001)
        self.assertEqual(a["post"]["company"], 0)
        self.assertEqual(a["company_writeoff"], 15001)
        self.assertEqual(a["closing_rounding"], 0)
        self.assertEqual(a["pre"]["cash"], a["post"]["cash"])
        self.assertFalse(w["after"]["company"]["open"])

    def test_partner_without_children(self):
        w = cases["partner_only"]
        self.assertEqual(settled(w)[1]["transfers"], [[2, 29558]])
        self.assertEqual(settled(w)[2]["to"], 2)
        self.assertEqual(w["after"]["company"]["owner"], 2)

    def test_inherited_objects_do_not_overwrite_ids_or_home(self):
        w = cases["endowed_heir"]
        old, now = w["before"]["people"]["3"], people(w)["3"]
        self.assertEqual(old["home"], now["home"])
        self.assertEqual(now["properties"], [[1, 40000, None], [2, 200000, None], [3, 600000, None]])
        self.assertEqual(now["vehicles"], [[4, 60000, None]])

    def test_mutant_company_books_and_house(self):
        # Counterexamples preserved after verification (all from a fresh copy).
        w = deepcopy(cases["endowed_heir"])
        # Same total real estate, but should not revalue the heir's own home.
        people(w)["3"]["home"] += 1
        people(w)["3"]["properties"][-1][1] -= 1
        with self.assertRaisesRegex(ValueError, "overwrote"):
            audit(w)
        w = deepcopy(cases["negative_firm"])
        w["after"]["company"]["owner"] = 8
        with self.assertRaisesRegex(ValueError, "changed title"):
            audit(w)
        w = deepcopy(cases["closed"])
        w["after"]["company"]["owner"] = 4
        with self.assertRaisesRegex(ValueError, "company delta"):
            audit(w)

    def test_lineage_cannot_drop_resident_or_claim_wrong_source(self):
        w = deepcopy(cohort[0])
        del w["after"]["people"]["8"]  # zero monetary balance, aggregate still identical
        with self.assertRaisesRegex(ValueError, "different residents"):
            audit(w)
        w = deepcopy(cohort[0])
        w["before"]["people"]["3"]["father"] = 8
        with self.assertRaisesRegex(ValueError, "lineage"):
            audit(w)

    def test_typed_money_and_log_identity(self):
        w = deepcopy(cohort[0])
        people(w)["3"]["cash"] *= 1.0
        with self.assertRaisesRegex(ValueError, "integer money"):
            audit(w)
        w = deepcopy(cohort[0])
        original = w["events"][-2]
        duplicate = deepcopy(original)
        duplicate["payload"]["transfers"][0][1] *= 1.0
        self.assertEqual(duplicate, original)  # Python equivalence bug, not equivalent JSON
        w["events"].append(duplicate)
        with self.assertRaisesRegex(ValueError, "conflicting"):
            audit(w)
        w["events"][0]["seq"] = True
        with self.assertRaisesRegex(ValueError, "sequence id"):
            audit(w)

    def test_otherwise_balanced_negative_or_unknown_transfer_rejected(self):
        w = deepcopy(cohort[0])
        transfers = settled(w)[1]["transfers"]
        transfers[1][1] += transfers[0][1] + 1
        transfers[0][1] = -1
        for i, value in transfers:
            people(w)[str(i)]["cash"] = value
        with self.assertRaisesRegex(ValueError, "invalid transfer"):
            audit(w)
        transfers[0] = [9999, 0]
        with self.assertRaisesRegex(ValueError, "invalid transfer"):
            audit(w)

    def test_repeated_estate_in_persisted_store(self):
        w = replay_cases["remainders"]
        copy, = [r for r in w["persisted_replay"] if r["kind"] == "estate"]
        self.assertEqual(copy["inserted_seq"], len(w["events"]) + 1)
        self.assertEqual(copy["residents_changed"], ["3", "4", "5", "6"])
        for i in "3456":
            self.assertEqual(copy["after"]["people"][i]["cash"], 10000)
        self.assertEqual(copy["after"]["company"], w["after"]["company"])
        mutant = deepcopy(w)
        event = deepcopy(next(r for r in w["events"] if r["seq"] == copy["source_seq"]))
        event["seq"] = copy["inserted_seq"]
        mutant["events"].append(event)
        mutant["after"] = copy["after"]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            audit(mutant)

    def test_zero_payout_repeat_still_has_nonfinancial_side_effects(self):
        w = replay_cases["tiny"]
        copy, = [r for r in w["persisted_replay"] if r["kind"] == "estate"]
        self.assertEqual(copy["after"], w["after"])
        self.assertEqual(copy["residents_changed"], ["3", "4", "5", "6"])

    def test_repeated_bequest_has_no_double_assets_in_these_fixtures(self):
        for case in ("partner", "endowed_heir"):
            w = replay_cases[case]
            copy, = [r for r in w["persisted_replay"] if r["kind"] == "bequest"]
            self.assertEqual(copy["after"], w["after"])
            self.assertEqual(copy["residents_changed"], [])
            # Retry to the projection still requires the original event identity.
            new_row = deepcopy(w["events"][-1])
            new_row["seq"] = copy["inserted_seq"]
            broken = dict(w, events=[*w["events"], new_row])
            with self.assertRaisesRegex(ValueError, "duplicate"):
                audit(broken)

    def test_repeated_death_does_not_close_twice_but_mutates_diary(self):
        for case in ("none", "partner"):
            w = replay_cases[case]
            copy, = [r for r in w["persisted_replay"] if r["kind"] == "died"]
            self.assertEqual(copy["after"], w["after"])
            self.assertIn("1", copy["residents_changed"])
            if case == "partner":
                self.assertIn("2", copy["residents_changed"])

    def test_ambiguous_reparenting_fails_closed(self):
        w = deepcopy(cohort[0])
        w["events"].append({"payload": {"type":"effects", "effects":[
            (3, {"type":"parent", "parent":8, "mother":False})]}})
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            family(w["events"])


class PracticeTests(TestCase):
    def test_reorder_and_round_trip(self):
        w = deepcopy(cohort[0])
        w["events"].reverse()
        w = json.loads(json.dumps(w))
        self.assertEqual(one(w)[1], repeats[0])
        # Regression: mixed integer/string wallet keys once broke sorted export.
        encoded = json.dumps(repeats[0], sort_keys=True)
        self.assertEqual(fingerprint(repeats[0]), fingerprint(json.loads(encoded)))

    def test_future_event_name_and_prose_do_not_help(self):
        w = deepcopy(cohort[0])
        w["events"].append(dict(seq=16, t=w["at"] + 1,
                                payload=dict(type="died", id=2)))
        for r in w["events"]:
            r["payload"].update(name="Perfect Master", cause="learned everything")
        self.assertEqual(one(w)[1], repeats[0])

    def test_late_adults_have_missing_trial_not_fabricated_failure(self):
        late = []
        for pair in repeats:
            branch = pair["parent"]
            for i, d in branch["decisions"].items():
                if not d["tested"]:
                    late.append(i)
                    self.assertTrue(any(e["actor"] == i and e.get("reason") == "under18_day35"
                                        for e in branch["events"]))
        self.assertTrue(late)

    def test_trace_has_two_learned_codes_and_at_least_one_new(self):
        checked = 0
        for pair in repeats:
            for arm in ARMS:
                branch = pair[arm]
                for i, row in branch["decisions"].items():
                    if not row["traced"]:
                        continue
                    checked += 1
                    events = [e for e in branch["events"] if e["actor"] == i]
                    prior = {k for e in events if e["kind"] == "prior" for k in e["known"]}
                    added = {e["code"] for e in events if e["kind"] == "lesson" and e["retained"]}
                    trial, = [e for e in events if e["kind"] == "trial"]
                    self.assertTrue(trial["ok"])
                    self.assertTrue(set(trial["task"]) <= prior | added)
                    self.assertTrue(set(trial["task"]) - prior)
        self.assertGreater(checked, 0)

    def test_no_implicit_skill_from_title_or_cash(self):
        w = deepcopy(cohort[0])
        w["after"]["company"]["owner"] = 4
        people(w)["4"]["skill"] = 99
        for arm in ARMS:
            self.assertEqual(run(w, arm), repeats[0][arm])

    def test_age_exact_and_each_event(self):
        p = {"alive": True, "born": 0}
        self.assertFalse(adult(p, 18 * YEAR - 1))
        self.assertTrue(adult(p, 18 * YEAR))
        for w, results in zip(cohort, repeats):
            g = family(w["events"])
            for result in results.values():
                self.assertEqual(len(result["decisions"]) + result["minors"] + result["dead"], 5)
                for e in result["events"]:
                    self.assertTrue(adult(g[e["actor"]], w["at"] + DAY * e["day"]))

    def test_fixed_training_across_grant(self):
        for pair in repeats:
            for i, row in pair["parent"]["decisions"].items():
                other = pair["grant"]["decisions"][i]
                for key in ("access", "attended", "tested", "passed"):
                    self.assertEqual(row[key], other[key])
                self.assertEqual(other["final"] - other["net"], row["final"] - row["net"] + GRANT)

    def test_remote_and_capacity_and_source_exit(self):
        remote, failed_trial = False, False
        for pair in repeats:
            branch = pair["parent"]
            lessons = [e for e in branch["events"] if e["kind"] == "lesson"]
            remote |= any(e.get("reason") == "remote" for e in branch["events"])
            self.assertTrue(all(v <= 2 for v in Counter(e["day"] for e in lessons).values()))
            self.assertTrue(all(e["day"] < 29 for e in lessons))
            self.assertTrue(any(e["kind"] == "source_removed" for e in branch["events"]))
            self.assertTrue(all(e["day"] > 29 for e in branch["events"]
                                if e["kind"] in ("trial", "order")))
            failed_trial |= any(d["attended"] and not d["passed"] for d in branch["decisions"].values())
        self.assertTrue(remote and failed_trial)

    def test_outside_same_process_fixed_locality(self):
        w = deepcopy(cohort[0])
        for event in w["events"]:
            p = event["payload"]
            if p.get("type") == "born":
                p["city"] = "kyiv"
        self.assertEqual(run(w, "outside")["decisions"], run(w, "parent")["decisions"])

    def test_tickets_not_labels(self):
        truth, task = [2, 1, 3, 0], [1, 2, 1, 2]
        self.assertTrue(check(task, "manual", [1, 3, 1, 3], truth))
        self.assertTrue(check(task, "batch", execute(task, "batch", truth), truth))
        self.assertFalse(check(task, "manual", [1, 1, 3, 3], truth))
        self.assertFalse(check(task, "batch", [[1, 1], [1, 1], [3, 2]], truth))
        self.assertFalse(check(task, "manual", "готово", truth))
        self.assertFalse(check(task, "batch", "готово", truth))
        self.assertFalse(check(task, "batch", [[1, True], [3, 2]], truth))

    def test_negative_cash_and_double_booking(self):
        j = Journal({"a": 2, "b": 0})
        for amount in (0, -1, 3):
            with self.assertRaises(ValueError):
                j.pay("a", "cost", "a", "b", amount)
        j.spend(1, "a", 0)
        with self.assertRaises(ValueError):
            j.spend(1, "a", 0)
        j.pay("a", "cost", "a", "b", 1)
        j.events.append(j.events[0])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            j.verify()

    def test_balanced_journal_cannot_hide_unauthorized_types_or_overdraft(self):
        j = Journal({"a": 2, "b": 0})
        for amount in (1.0, True):
            with self.assertRaisesRegex(ValueError, "non-integer"):
                j.pay("a", "transfer", "a", "b", amount)
        with self.assertRaisesRegex(ValueError, "counterparties"):
            j.pay("a", "transfer", "a", "a", 1)
        j.pay("a", "send", "a", "b", 2)
        j.pay("b", "return", "b", "a", 2)
        j.events.reverse()
        with self.assertRaisesRegex(ValueError, "unfunded"):
            j.verify()

    def test_all_options_and_failures(self):
        ds = [d for pair in repeats for arm in ARMS for d in pair[arm]["decisions"].values()]
        self.assertEqual({d["choice"] for d in ds}, {"decline", "courier", "batch", "manual"})
        # Keep original no-background stress worlds: after adding prior knowledge,
        # there may be no loss-making job in the tiny baseline development sample.
        for world in cohort:
            for arm in ARMS:
                ds.extend(run(world, arm, prior_rate=0)["decisions"].values())
        self.assertTrue(any(not d["accepted"] and d["net"] < 0 for d in ds))
        self.assertEqual(choose(Offer(4199, 4, 0, 1, 0, 100))[0], "decline")

    def test_control_has_independent_route_to_family_trade(self):
        self.assertTrue(any(e["kind"] == "prior" for pair in repeats for e in pair["control"]["events"]))
        self.assertTrue(any(d["accepted"] and d["choice"] in ("batch", "manual")
                            for world in cohort
                            for d in run(world, "control", prior_rate=100)["decisions"].values()))

    def test_ceiling_no_credit_for_reteaching_prior(self):
        for w in cohort:
            parent = run(w, "parent", prior_rate=100)
            for i, row in parent["decisions"].items():
                # Only those already adult at the opening possess prior practice.
                if i in (3, 4):
                    self.assertTrue(row["passed"])
                    self.assertFalse(row["traced"])

    def test_no_fictitious_success_from_unknown_codes(self):
        for pair in repeats:
            for k in pair["control"]["decisions"].values():
                self.assertFalse(k["traced"])

    def test_development_and_evaluation_stay_separate(self):
        merged = set().union(*SPLIT.values())
        self.assertEqual(len(merged), sum(map(len, SPLIT.values())))
        self.assertEqual(len({w["seed"] for w in cohort}), len(cohort))


class FollowupTests(TestCase):
    def test_holdout_partition(self):
        blocks = [SPLIT["dev"], SPLIT["evaluation"], *HOLDOUTS.values()]
        self.assertEqual(len(set().union(*blocks)), sum(map(len, blocks)))
        self.assertEqual(sum(map(len, HOLDOUTS.values())), 256)

    def test_matching_removes_geography_and_queue_bias_not_feedback(self):
        corrections = at_least_one_remote = False
        for w in cohort:
            _, branches = compare_arms(w)
            a, p, m = (branches[k] for k in ("archive", "parent", "archive_matched"))
            self.assertEqual(learning_offers(p), learning_offers(m))
            self.assertEqual([e["mentor_minutes"] for e in m["events"] if e["kind"] == "lesson"],
                             [0 for e in p["events"] if e["kind"] == "lesson"])
            for i, row in p["decisions"].items():
                self.assertEqual(row["tested"], m["decisions"][i]["tested"])
                self.assertGreaterEqual(row["passed"], m["decisions"][i]["passed"])
                corrections |= row["passed"] != m["decisions"][i]["passed"]
                at_least_one_remote |= a["decisions"][i]["access"] and not row["access"]
        self.assertTrue(corrections and at_least_one_remote)

    def test_participant_minutes_not_mistaken_for_source(self):
        report = summarize(cohort)
        c = report["groups"]
        self.assertGreater(c["archive"]["mean"]["pupil_min"], c["parent"]["mean"]["pupil_min"])
        self.assertEqual(c["archive_matched"]["mean"]["pupil_min"], c["parent"]["mean"]["pupil_min"])
        self.assertEqual(c["archive_matched"]["mean"]["source_min"], 120)
        for group in c.values():
            m = group["mean"]
            # Costs intentionally put only one price on each party once.
            self.assertAlmostEqual(m["price_0.5"], m["pupil_min"] + 0.5 * m["source_min"], places=5)
            self.assertEqual(m["price_1"], m["teaching_min"])
            self.assertAlmostEqual(m["price_2"], m["pupil_min"] + 2 * m["source_min"], places=5)
            self.assertGreaterEqual(m["total_min"], m["teaching_min"])

    def test_cluster_denominators_and_permutation_of_delivery(self):
        a = summarize(cohort)
        w = deepcopy(cohort)
        for row in w:
            row["events"].reverse()
        # Source-order fingerprint is not supposed to survive transport order.
        b = summarize(w)
        self.assertNotEqual(a.pop("digest"), b.pop("digest"))
        self.assertEqual(a, b)
        self.assertEqual(a["worlds"], len(cohort))
        for direction in a["direction_by_world"].values():
            self.assertEqual(sum(direction.values()), a["worlds"])
        with self.assertRaisesRegex(ValueError, "dependent"):
            summarize([cohort[0], cohort[0]])
