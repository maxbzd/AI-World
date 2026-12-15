"""Проверки границ парного протокола и ложного повышения качества."""
import copy
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import compare_v2 as c
from test_compare import fixture


def pair():
    r = fixture()
    key = r["a"]["need"]
    _, step = next(k for k in c.REFINED if k[0] == key)
    _, field, title, stop = c.REFINED[key, step]
    action = dict(r["b"], field=field, title=title,
                  method=f"{step}. {c.FRAMES['research']} Стоп: {stop}.")
    r["owner"] = 1
    r["balanced"] = dict(mode="candidate", action=action, error=None,
                         evidence=dict(practice=12.0, profession=True, learned=None), **{"pass": None})
    r["flat"] = copy.deepcopy(r["balanced"])
    return r


class SupersedingControls(unittest.TestCase):
    def test_round_trip_and_comparable_pairs(self):
        r = pair()
        c.validate_record(r, 1, 0, 200)
        snapshot = {9: dict(rows=[r], people=12, until=200)}
        fixed = c.project(snapshot, "balanced")
        summary = c.summary(fixed, True)
        self.assertEqual(summary["all"]["a"]["n"], summary["all"]["b"]["n"])
        self.assertEqual(summary["control_changes"], 0)
        self.assertTrue(c.evidence(r, "balanced"))

    def test_empty_world_bogus_readiness_and_bad_digest(self):
        w = dict(seed=96701, people=12, weeks=52, until=524160,
                 initial=34, digest=56, rows=[pair()], schema="idea-diversity/v2", pack="kyiv-2019")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "w.jsonl"
            def write(obj):
                p.write_text(json.dumps(obj) + "\n", encoding="utf-8")
            write(w)
            self.assertEqual(len(c.load(p, 96701, 1)), 1)
            for change in (dict(rows=[]), dict(initial=True), dict(digest=-1), dict(pack="другой")):
                write(dict(w, **change))
                with self.assertRaises(ValueError):
                    c.load(p, 96701, 1)
            write(w)
            with self.assertRaises(ValueError):
                c.load(p, 96701, 18)

    def test_false_verdicts_reused_rank_or_time_go_backwards(self):
        r = pair()
        for changed in (dict(r, owner=0), dict(r, owner=True), dict(r, created=-1),
                        dict(r, id=True), dict(r, pass_="extra", a_error=False)):
            with self.assertRaises(ValueError):
                c.validate_record(changed, 1, 0, 200)
        with self.assertRaises(ValueError):
            c.validate_record(r, 2, 0, 200)
        with self.assertRaises(ValueError):
            c.validate_record(r, 1, r["created"] + 1, 200)

    def test_source_rewrite_and_fabricated_experience_are_detected(self):
        r = pair()
        r["a"]["parent"] = 40
        c.v1.inspect(r)
        protected = dict(mode="protected", action=copy.deepcopy(r["a"]), error=None,
                         evidence=None, **{"pass": None})
        r.update(balanced=protected, flat=copy.deepcopy(protected))
        c.validate_record(r, 1, 0, 200)
        protected["action"]["parent"] = 41
        with self.assertRaisesRegex(ValueError, "исходная ссылка"):
            c.validate_record(r, 1, 0, 200)
        r = pair()
        r["flat"]["evidence"]["practice"] = float("nan")
        with self.assertRaisesRegex(ValueError, "свидетельство"):
            c.validate_record(r, 1, 0, 200)

    def test_numeric_alias_cannot_masquerade_as_existing_reference(self):
        r = pair()
        r["a"]["invite"] = r["b"]["invite"] = 1
        for arm in c.POLICIES:
            r[arm]["action"]["invite"] = 1
        c.validate_record(r, 1, 0, 200)
        r["flat"]["action"]["invite"] = True
        with self.assertRaisesRegex(ValueError, "ID ссылки"):
            c.validate_record(r, 1, 0, 200)
        r["a"]["parent"] = 1
        for arm in c.POLICIES:
            r[arm] = dict(mode="protected", action=copy.deepcopy(r["a"]), error=None, evidence=None, **{"pass": None})
        c.validate_record(r, 1, 0, 200)
        r["balanced"]["action"]["parent"] = 1.0
        with self.assertRaisesRegex(ValueError, "ID ссылки"):
            c.validate_record(r, 1, 0, 200)

    def test_reserve_abstention_is_not_a_success(self):
        r = pair()
        r["flat"] = dict(mode="abstain", action=None, error=None, evidence=None, **{"pass": "нет резерва"})
        c.validate_record(r, 1, 0, 200)
        self.assertFalse(c.accepted(r, "flat"))
        r["flat"]["error"] = "ошибка"
        with self.assertRaisesRegex(ValueError, "добровольный отказ"):
            c.validate_record(r, 1, 0, 200)

    def test_candidate_language_and_context_cannot_be_changed_by_report(self):
        r = pair()
        for key, value in (("method", "Другое вмешательство."),
                           ("track", "art"), ("invite", 35), ("field", "made_up")):
            other = copy.deepcopy(r)
            other["balanced"]["action"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                c.validate_record(other, 1, 0, 200)
        local_key, card = next((k, x) for k, x in c.v1.CITY.items() if x["id"] == "kyiv.central-walk")
        city, need = local_key
        g = card["game"]
        r["a"].update(need=need, field=g["skills"][0],
                      method=f"{c.v1.catalog.INTRO['research']} {g['check']} {g['constraints']}")
        r.update(city=city, b=None, **{"pass": "нет резерва"})
        cid, step = next(i for i in c.REFINED if i[0] == card["id"])
        _, field, title, stop = c.REFINED[cid, step]
        short = f"{step}. {c.FRAMES['research']} Стоп: {stop}."
        for k in c.POLICIES:
            r[k]["action"].update(need=need, field=field, title=title, method=f"{short} {g['constraints']}")
        c.validate_record(r, 1, 0, 200)
        with patch.dict(card, available_year=2020), self.assertRaisesRegex(ValueError, "будущего"):
            c.validate_record(r, 1, 0, 200)
        r["flat"]["action"]["method"] = short
        with self.assertRaisesRegex(ValueError, "условие"):
            c.validate_record(r, 1, 0, 200)

    def test_measuring_the_wrong_thing_does_not_pass_editorial_gate(self):
        gate = lambda x, y: c.editorial_gate({"a": Counter(x), "b": Counter(y)})
        self.assertFalse(gate({"ok": 12}, {"metric": 12})["measure"])
        self.assertFalse(gate({"ok": 12}, {"bad": 1, "ok": 11})["meaning"])
        self.assertFalse(gate({"ok": 12}, {"unsure": 1, "ok": 11})["uncertain"])

    def test_frozen_evidence_cannot_be_reassigned(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "labels.tsv"
            p.write_text("id\tsha256\trelation\tfirst\tsecond\twhy\n"
                         + ("01\txyz\tdifferent\tok\tok\tостатки\n" * 42), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "предъявленной паре"):
                c.read_editorial([("hash", "ab", 0., [])] * 42, p)
