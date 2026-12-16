"""Negative and boundary checks for #69. Run with unittest; no native dependencies."""
from copy import deepcopy
import itertools
import unittest
import subprocess
import sys

import audit
import report
import run69


def menu():
    return {"skills": ["repair", "mechanics"], "offers": [
        {"terms": {"seats": 3}, "skill": "repair", "status": "refuted"},
        {"terms": {"seats": 3}, "skill": "mechanics", "status": "confirmed"}],
        "people": [{"goal": "mechanics" if i < 3 else "repair", "eligible": [1, 2]} for i in range(6)]}


class Planner(unittest.TestCase):
    def test_strict_better_and_cautious(self):
        p = run69.choose(menu())
        self.assertEqual(p["D"], tuple(range(6)))
        self.assertEqual(p["M"], (3, 4, 5, 0, 1, 2))
        self.assertEqual(p["R"], (3, 4, 5, -1, -1, -1))
        self.assertEqual(p["D"], p["T"])
        self.assertEqual(p["P"], p["M"])
        self.assertEqual(p["U"], (-1,)*6)

    def test_expensive_and_missing(self):
        m = menu()
        for p in m["people"]:
            p["eligible"] = []
        m["offers"] = [None, None]
        self.assertTrue(all(plan == (-1,)*6 for plan in run69.choose(m).values()))

    def test_cli_loads_own_report_in_fresh_process(self):
        # unittest imports report first. CLI imports control first; exercise that order.
        cmd = ("import run69,inspect,pathlib;"
               "print(pathlib.Path(inspect.getfile(run69.write)).resolve())")
        path = subprocess.check_output([sys.executable, "-B", "-c", cmd],
                                       cwd=run69.HERE, text=True).strip()
        self.assertEqual(path, str(run69.HERE / "report.py"))

    def test_holdout_fresh(self):
        groups = list(run69.SERIES.values())
        seeds = [s for group in groups for s, _ in group]
        self.assertEqual(len(seeds), len(set(seeds)))
        self.assertEqual({t for _, t in groups[2]}, {3, 4})
        self.assertFalse({3, 4} & {t for group in groups[:2] for _, t in group})

    def test_no_promotion_to_ineligible(self):
        m = menu()
        m["people"][3]["eligible"] = [2]
        m["people"][4]["eligible"] = [2]
        p = run69.choose(m)
        self.assertTrue(p["D"][3] >= 3 and p["D"][4] >= 3)
        self.assertEqual(p["D"][3:5], p["M"][3:5])

    def test_all_six_person_eligibility_patterns(self):
        # Two workshops; each person accepts either, both, or neither.
        m = menu()
        for allowed in itertools.product(([], [1], [2], [1, 2]), repeat=6):
            for p, a in zip(m["people"], allowed):
                p["eligible"] = a
            plans = run69.choose(m)
            d, x = plans["D"], plans["M"]
            self.assertEqual(sorted(d), sorted(x))
            self.assertEqual([i < 0 for i in d], [i < 0 for i in x])
            self.assertTrue(all(j == -1 or j//3+1 in a for j, a in zip(x, allowed)))
            def aligned(plan):
                return sum(j//3 == int(i < 3) for i, j in enumerate(plan))
            self.assertGreaterEqual(aligned(x), aligned(d))
            self.assertEqual(run69.swap(x, run69.board(m), [1]*3+[0]*3), x)

    def test_no_posthoc_leak(self):
        x = menu()
        planned = run69.choose(x)
        for doc in x["offers"]:
            doc.update(sound=False, sales=12, passed=False)
        self.assertEqual(run69.choose(x), planned)


class Evidence(unittest.TestCase):
    def test_no_solution_in_request(self):
        titles = ["Рефрен", "Переход"]
        audit.request_check("Где заниматься?", titles)
        with self.assertRaises(ValueError):
            audit.request_check("Заранее выбрать РЕФРЕН", titles)

    def test_followup_cannot_discard_initial_buyers(self):
        with self.assertRaises(ValueError):
            audit.followup([dict(firm=1)], dict(choices=[], new_events=2), [])

    def test_mock_portrait_cache_is_not_an_external_call(self):
        audit.validate_cache([("character","mock-v1",13)])
        for records in [[], [("character","mock-v1",12)], [("character","other",13)],
                        [("character","mock-v1",13), ("reflect","other",1)]]:
            with self.assertRaises(ValueError):
                audit.validate_cache(records)

    def test_birth_skill_can_be_omitted_but_not_overridden(self):
        p = {"portrait":{"mind":{"intelligence":80}}}
        self.assertEqual(audit.portrait_skill(12,p), 48)
        self.assertEqual(audit.portrait_skill(55,{**p,"initial_skill":None}), 55)
        with self.assertRaises(ValueError):
            audit.portrait_skill(12,{**p,"initial_skill":90})

    def test_independence(self):
        doc = dict(registered=4, workshop=12, reviews=[[6,3,"supports"],[8,4,"supports"]],
                   status="confirmed")
        audit.verify_review(doc)
        for n, who in [(1, 4), (13, 4), (8, 3), (8, 1), (8, 7)]:
            bad = deepcopy(doc)
            bad["reviews"][1][:2] = [n, who]
            with self.assertRaises(ValueError):
                audit.verify_review(bad)

    def test_no_credit_for_partial_confirmation(self):
        doc = dict(registered=4, workshop=12, reviews=[[6,3,"supports"],[8,4,"inconclusive"]],
                   status="confirmed")
        with self.assertRaises(ValueError):
            audit.verify_review(doc)
        doc["status"] = "unverified"
        audit.verify_review(doc)

    def test_gross_not_net(self):
        t = dict(owner=1, price_minor=1000, tax_minor=50, commission_minor=20)
        bid = dict(op="sale", **t)
        fx = [[7,dict(type="business_cash",id=1,amount=930)], [7,dict(type="cash",amount=-1000)]]
        self.assertEqual(audit.purchase(fx,7,bid,dict(terms=t)), 1000)
        for altered in [fx[:1], fx+[fx[-1]], [fx[0], [8,fx[1][1]]]]:
            with self.assertRaises(ValueError):
                audit.purchase(altered,7,bid,dict(terms=t))

    def test_no_change_in_buyer_set(self):
        d = [dict(who=7,charge=70,minutes=180,firm=1),dict(who=8,charge=0,minutes=60,firm=None)]
        audit.parity(d, d)
        for key, val in [("firm",2), ("charge",72), ("minutes",120), ("who",8)]:
            bad = deepcopy(d)
            bad[0][key] = val
            with self.assertRaises(ValueError):
                audit.parity(d,bad)

    def test_measure_zero_and_harm(self):
        self.assertEqual(report.contrast([[0]*6]), (0,0,0,0,6,0))
        self.assertEqual(report.contrast([[-1]*6]), (-1,-1,-1,0,0,6))
        self.assertEqual(report.contrast([[1]*6,[-1]*6]), (0,-1,1,6,0,6))

    def test_digest_uses_session_not_sale_or_later_step(self):
        doc = dict(id=7, firm=1, published=30, registered=31, reviews=[[33,3,"supports"],
                    [34,4,"inconclusive"]], workshop=37)
        a = [dict(firm=1, reply="sale", response=40+i, adopt=44+i, application=d)
             for i,d in enumerate([-1.,0.,1.])]
        refs = audit.sources(doc,a,{})
        card = dict(kind="idea",id=7,adopters=3,attendees=3,skill=dict(measured=3,up=1,down=1),
                    sources=[dict(seq=str(n),fact=f) for n,f in refs.items()])
        self.assertEqual(audit.digest_sources([card],[doc],a,{}),11)
        card["skill"]["up"] = 3
        with self.assertRaises(ValueError):
            audit.digest_sources([card],[doc],a,{})

    def test_ticket_not_adoption_and_stop_preserves_history(self):
        doc = dict(id=7, firm=1, published=30, registered=31, reviews=[[33,3,"supports"],
                    [34,4,"inconclusive"]], workshop=37)
        a = [dict(firm=1, reply="sale", response=41, adopt=44),
             dict(firm=1, reply="refuse", response=42, adopt=45)]
        expected = audit.sources(doc,a,{1:51})
        self.assertEqual((expected[41],expected[44],expected[45],expected[51]),
                         ("ticket","adopted","adopted","stopped"))
        self.assertNotIn(42,expected)
        card = dict(kind="idea",id=7,adopters=2,attendees=1,skill=None,
                    sources=[dict(seq=str(n),fact=f) for n,f in expected.items()])
        self.assertEqual(audit.digest_sources([card],[doc],a,{1:51}),9)
        for change in [dict(sound=True),dict(skill={}),dict(attendees=2),
                       dict(sources=card["sources"][:-1]),dict(sources=card["sources"]*2)]:
            with self.assertRaises(ValueError):
                audit.digest_sources([{**card,**change}],[doc],a,{1:51})


if __name__ == "__main__":
    unittest.main()
