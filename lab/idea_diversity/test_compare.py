"""Подмена данных должна ломать проверку, а не давать выигрыш."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import compare as c


def fixture():
    k, step = next(iter(c.RECIPES))
    _, field, title, stop = c.RECIPES[k, step]
    a = dict(op="propose", title="Ночная смена · передача", need=k, field="teaching",
             track="research", invite=None, parent=None,
             method="Передавать задание от утренней группы вечерней. "
                    "Сравнить долю законченных курсов в пробной и контрольной группах.")
    b = dict(a, title=title, field=field,
             method=f"{step}. {c.LIMITS['research']} Стоп: {stop}.")
    return {"id": 1, "created": 1, "city": "kyiv", "a": a, "b": b,
            "a_error": None, "b_error": None, "pass": None}


class Controls(unittest.TestCase):
    def test_title_only_does_not_make_a_new_pair(self):
        row = fixture()
        c.inspect(row)
        changed = copy.deepcopy(row)
        changed["id"] = 2
        for k in ("a", "b"):
            changed[k].update(title="Совсем другая вывеска", field="coding")
        w = {95101: dict(rows=[row, changed], people=12, until=10)}
        for data in c.classify(w).values():
            self.assertEqual(c.pairs(data), 1)
        self.assertAlmostEqual(c.THRESHOLD, 2 / 3)

    def test_wrong_field_missing_failure_and_swapped_invitation(self):
        row = fixture()
        c.inspect(row)
        for key, value in (("field", "made_up"), ("method", row["b"]["method"].split(" Стоп:")[0]),
                           ("invite", 45), ("method", row["a"]["method"])):
            with self.subTest(key=key), self.assertRaises(ValueError):
                c.inspect(dict(row, b=dict(row["b"], **{key: value})))

    def test_city_constraints_year_and_place(self):
        row = fixture()
        city, need = next(key for key, card in c.CITY.items() if card["id"] == "kyiv.central-walk")
        card = c.CITY[city, need]
        game = card["game"]
        row["a"].update(need=need, field=game["skills"][0],
                        method=f"{c.catalog.INTRO['research']} {game['check']} {game['constraints']}")
        key, step = next(item for item in c.RECIPES if item[0] == card["id"])
        _, field, title, stop = c.RECIPES[key, step]
        short = f"{step}. {c.LIMITS['research']} Стоп: {stop}."
        row["b"].update(need=need, field=field, title=title, method=f"{short} {game['constraints']}")
        c.inspect(row)
        with self.assertRaises(ValueError):
            c.inspect(dict(row, city="berlin"))
        with self.assertRaises(ValueError):
            c.inspect(dict(row, b=dict(row["b"], method=short)))
        with patch.dict(card, available_year=2020), self.assertRaises(ValueError):
            c.inspect(row)

    def test_pass_and_response_are_exclusive(self):
        row = fixture()
        row["pass"] = "нет резерва"
        with self.assertRaises(ValueError):
            c.inspect(row)
        row["b"] = None
        c.inspect(row)
        self.assertEqual(c.paired(dict(rows=[row])), [])

    def test_replayed_or_missing_world(self):
        w = dict(seed=95101, weeks=52, until=524160, people=12, rows=[fixture()])
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "trial.jsonl"
            for count in (1, 2):
                p.write_text((json.dumps(w) + "\n") * count, encoding="utf-8")
                with self.assertRaises(ValueError):
                    c.load(p, 95101)

    def test_labels_do_not_move_to_a_different_pair(self):
        fake = [("wrong-sha", "ab", 1.0, [])] * 30
        with self.assertRaisesRegex(ValueError, "другой пары"):
            c.reviews(fake)
