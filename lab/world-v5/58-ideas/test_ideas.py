"""Boundary and regression cases. No Cargo, user profiles, or external services."""
import copy
import itertools
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import ideas
import report
import run
import source
import verify

EMPTY = ((),) * 6
EASY = (tuple(range(6)),) * 6
TRAP = ((0, 1), (0,), (), (), (), ())
SCARCE = ((0,),) * 6


def case(skills=("fitness", "teamwork"), need=next(iter(source.TOPICS))):
    stock = dict(op="propose", title="Проверка", need=need, parent=None, track="civic",
                 method=source.STOCK[need]["civic"], invite=None, field="language")
    lessons = [dict(seq=i+3, at=99-i, who=7, subject=s, minutes=45, kind="book")
               for i, s in enumerate(skills)]
    return dict(seq=42, at=105, seed=58000, who=7, a=stock, lessons=lessons)


class Stock(unittest.TestCase):
    def test_exact_track_not_prefix(self):
        a = case()["a"]
        self.assertTrue(source.eligible(a))
        self.assertTrue(source.eligible(dict(a, title="Сенсация")))
        self.assertFalse(source.eligible(dict(a, method=a["method"] + " Совсем другой способ.")))
        self.assertFalse(source.eligible(dict(a, track="venture")))
        self.assertFalse(source.eligible(dict(a, parent=8)))

    def test_source_filters(self):
        rows = []
        def log(at, kind, event, who=7):
            rows.append((len(rows)+1, at, kind, who, json.dumps(event)))
        def act(at, action):
            log(at, "action_resolved", dict(id=7, actions=[action]))
        def learn(at, subject, actor=7, ok=True, diff=1):
            session = dict(change="session", skill=dict(last_title="Тест"),
                           entry=dict(subject=subject, at=at, change=diff, minutes=50, activity="book"))
            effect = [actor, dict(type="life", record=session)]
            act(at, dict(ok=ok, primitive=dict(kind="leisure"), effects=[effect]))

        log(0, "world_created", dict(seed=58000))
        log(0, "born", dict(id=7, born=-20*525960, real=False))
        learn(1, "expired")
        learn(199999, "teamwork")
        learn(199999, "teamwork")
        learn(199999, "negative", diff=-1)
        learn(199999, "foreign", actor=9)
        learn(199999, "unsuccessful", ok=False)
        learn(200000, "same-time")
        for need in (next(iter(source.TOPICS)), sorted(source.UNSEEN)[0]):
            p = dict(kind="initiative", action=case(need=need)["a"])
            act(200000, dict(ok=True, primitive=p, effects=[], minutes=30, price=None))
        learn(200001, "future")
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp)/"synthetic.db"
            con = sqlite3.connect(db)
            con.execute("create table llm_calls(c)")
            con.execute("create table events(seq,t,kind,subject,payload)")
            con.executemany("insert into events values(?,?,?,?,?)", rows)
            con.commit()
            self.assertEqual(source.read(db, 58000, True)[0]["selected"], 1)
            report_, selected = source.read(db, 58000, False)
            self.assertEqual(report_["selected"], 2)
            self.assertEqual([x["subject"] for x in selected[0]["lessons"]], ["teamwork"])
            self.assertEqual(selected[0]["lessons"][0]["seq"], 5)
            with self.assertRaisesRegex(ValueError, "seed"):
                source.read(db, 58001, False)
            con.execute("delete from events where seq=4")
            con.commit()
            with self.assertRaisesRegex(ValueError, "journal"):
                source.read(db, 58000, False)
            con.execute("insert into llm_calls values(1)")
            con.commit()
            con.close()
            with self.assertRaisesRegex(ValueError, "nonlocal"):
                source.read(db, 58000, False)

    def test_no_identity_or_title_novelty(self):
        x = case()
        y = copy.deepcopy(x)
        y["a"]["title"] = "Революционный стартап"
        self.assertEqual(ideas.pool(x), ideas.pool(y))
        with patch.object(ideas, "fingerprint", return_value="same"):
            self.assertFalse(ideas.pool(y))

    def test_no_hidden_budget_or_business(self):
        x = case()
        with self.assertRaisesRegex(ValueError, "unapproved"):
            run.audit(x, dict(x["a"], track="venture"))
        for need in source.TOPICS:
            r = case(need=need)
            for plan in itertools.product(ideas.QUEUE_FROM, ideas.CHOICE_FROM):
                a = ideas.describe(r, ideas.Candidate(plan, ""))
                run.audit(r, a)
                self.assertIn(ideas.FALSIFY, a["method"])
                self.assertLessEqual(len(a["method"]), 240)


class Knowledge(unittest.TestCase):
    def test_must_have_two_areas(self):
        for topics in [(), ("fitness",), ("fitness", "recovery"), ("music", "language")]:
            self.assertFalse(ideas.pool(case(topics)))
        self.assertEqual(len(ideas.pool(case())), 1)

    def test_invalid_history(self):
        for change in [dict(who=8), dict(seq=42), dict(at=105), dict(at=-130000), dict(minutes=0)]:
            r = case()
            r["lessons"][0].update(change)
            with self.assertRaisesRegex(ValueError, "provenance"):
                ideas.pool(r)

    def test_offers_do_not_see_closed_data(self):
        x = case()
        with patch.object(ideas, "boards", side_effect=AssertionError("leak")):
            offers, n, missed = ideas.propose(x, [TRAP]*8)
            self.assertEqual(n, 1)
            self.assertEqual(missed, 40)
            self.assertEqual(offers["C"].plan, ("waves", "swap"))
            self.assertEqual(offers["C"].tested, offers["E"].tested)

    def test_abstention(self):
        for r, board in [(case(), EASY), (case(), EMPTY), (case(), SCARCE), (case(()), TRAP)]:
            offer = ideas.propose(r, [board]*8)[0]["C"]
            self.assertIsNone(offer.plan)
            self.assertTrue(offer.reason)
            self.assertIsNone(ideas.describe(r, offer))

    def test_cap_dedup_aliases(self):
        x = case(("writing", "music", "fitness", "finance", "cleaning", "empathy",
                  "negotiation", "teamwork", "drawing", "recovery", "statistics", "mentoring"))
        pool = ideas.pool(x)
        self.assertEqual(len(pool), 6)
        self.assertEqual(len(set(map(ideas.fingerprint, pool))), 6)
        self.assertEqual(ideas.pool(x), ideas.pool(copy.deepcopy(x)))
        for (q, p), (s, t) in pool.items():
            self.assertIn(s["subject"], ideas.QUEUE_FROM[q])
            self.assertIn(t["subject"], ideas.CHOICE_FROM[p])
            self.assertNotEqual(ideas.SKILLS[s["subject"]][1], ideas.SKILLS[t["subject"]][1])


class Evaluation(unittest.TestCase):
    def test_alternating_path(self):
        self.assertEqual(ideas.apply(ideas.BASELINE, TRAP), (0, -1, -1, -1, -1, -1))
        self.assertEqual(ideas.apply(("fifo", "swap"), TRAP), (1, 0, -1, -1, -1, -1))
        self.assertEqual(run.optimal(TRAP), 2)
        self.assertEqual(run.optimal(SCARCE), 1)

    def test_exhaustive_small_subgraphs(self):
        # Every 3×3 binary graph. Cross-check a different brute force oracle.
        for bits in range(512):
            board = tuple(tuple(j for j in range(3) if bits & (1 << (3*i+j))) for i in range(3))
            board += ((),) * 3
            brute = max(sum(j in board[i] for i, j in enumerate(xs))
                        for xs in itertools.permutations(range(3)))
            self.assertEqual(brute, run.optimal(board))
            for plan in itertools.product(ideas.ORDER, ideas.PICK):
                run.verify(board, ideas.apply(plan, board), brute)

    def test_invalid_allocations_and_displacement(self):
        for out in ((0, 0, -1, -1, -1, -1), (0, 1, -1, -1, -1, -1), (0,)):
            with self.assertRaises(ValueError):
                run.verify(TRAP, out, 2)
        self.assertEqual(ideas.gain([(1, -1)], [(-1, 1)]), (0, 1))
        self.assertEqual(ideas.gain([(1, 0)], [(-1, 1)]), (-1, 1))
        for bad in [(1, 1), (-1,), (7,), (False,)]:
            with self.assertRaises(ValueError):
                ideas.apply(ideas.BASELINE, (bad,) + EMPTY[1:])

    def test_seed_and_split(self):
        def sample(seed, label):
            return tuple(ideas.boards((seed, 12), label, 8))
        self.assertNotEqual(sample(58000, "open"), sample(58000, "closed"))
        self.assertNotEqual(sample(58000, "closed"), sample(58001, "closed"))
        self.assertEqual(sample(58000, "closed"), sample(58000, "closed"))

    def test_blind_no_outcome_labels(self):
        sample = case()
        sample["arms"] = {a: dict(plan=ideas.BASELINE, legal=True, outcome="SECRET") for a in "ABC"}
        packet, key = report.blind([sample])
        self.assertNotIn("SECRET", packet)
        self.assertNotIn("против очереди", packet)
        self.assertIn("3 дополнительных пар против скрытого эталона", packet)
        self.assertNotIn("58000", packet)
        self.assertNotIn("SECRET", key)
        self.assertEqual(len(key.splitlines()), 3)
        self.assertTrue(all(line.endswith('\t""\t""\t""\t""') for line in packet.splitlines()[1:]))
        self.assertEqual({line.split("\t")[0] for line in packet.splitlines()[1:]},
                         {line.split("\t")[0] for line in key.splitlines()})

    def test_club_failure_and_equal_exposure(self):
        r = case(need=list(source.TOPICS)[5])
        r["arms"] = {a: dict(allocations=[(3, -1, 4, 1, 2, 0)]) for a in ideas.ARMS}
        r["arms"]["A"]["allocations"] = [(-1, 5, -1, 3, -1, -1)]
        def answer(bridge, mode, root, rows):
            return [f"same {6-row.count('-1')} 1 0 reopened" for row in rows]
        with patch.object(run, "invoke", side_effect=answer):
            outcomes = run.meetings([r], None)
            self.assertEqual([x["attempts"] for x in outcomes[5:]], [2]*5)
            self.assertEqual(outcomes[0]["seed"], 588001)
            held = run.meetings([dict(r, seed=source.TEST[0])], None)
            self.assertEqual(held[0]["seed"], 588025)
            self.assertGreater(held[0]["seed"], outcomes[0]["seed"] + 23)
            self.assertTrue(all(x["attended"] == 0 and x["booked"] == 1 for x in outcomes))
        with patch.object(run, "invoke", return_value=["same 2 0 1 end"]*10):
            with self.assertRaisesRegex(ValueError, "false meeting"):
                run.meetings([r], None)

    def test_tampered_public_source(self):
        record = {"minute": "100", "stock-skill": "design",
                  "C-source": "3:70:book:fitness:30;5:96:experience:teamwork:4"}
        verify.evidence(record, "C", ("waves", "swap"), 6)
        for bad in ("3:70:book:fitness:30;5:101:experience:teamwork:4",
                    "3:70:book:fitness:30;5:95:experience:recovery:4",
                    "3:70:book:fitness:30"):
            with self.assertRaises(ValueError):
                verify.evidence({**record, "C-source": bad}, "C", ("waves", "swap"), 6)

    def test_preserve_refusal_and_missing_sources(self):
        r = case(())
        r.update(arms={}, capacity=0, open_missed=8)
        for arm in ideas.ARMS:
            r["arms"][arm] = dict(plan=None, legal=None, slots=55, displaced=0, evidence=())
        fields = report.ledger([r]).splitlines()
        values = dict(zip(fields[0].split("\t"), fields[1].split("\t"), strict=True))
        self.assertEqual((values["B-source"], values["C-plan"], values["C-slots"]), ("-", "-", "55"))

    def test_rejection_reverts_without_credit(self):
        r = case()
        r["arms"] = {"A": dict(plan=ideas.BASELINE, legal=True, offer=r["a"]),
                     "C": dict(plan=("tight", "swap"), legal=False, offer=r["a"], tested=1)}
        run.assess(r)
        self.assertEqual(r["arms"]["C"]["change"], 0)
        self.assertEqual(report.count([r], "C")["legal"], 0)
        self.assertEqual(report.count([r], "C")["unclear"], 0)


if __name__ == "__main__":
    unittest.main()
