import copy
import unittest

import assess as a


class Controls(unittest.TestCase):
    def setUp(self):
        x = a.CITIES
        n = next(n for n in x.values() if n["id"] == "lviv.cobbles")
        game = n["game"]
        baseline = dict(op="propose", title="Проба", method=game["check"]+" "+game["constraints"],
                        need=n["problem"], field=game["skills"][0], track="civic", invite=7, parent=None)
        key, step = next(k for k in a.EXTRA if k[0] == n["id"])
        _, field, name, stop = a.EXTRA[key, step]
        alt = dict(baseline, title=f"{name} · {n['audience']}", field=field,
                   method=f"{step}. До/после: две партии. Стоп: {stop}. {game['constraints']}")
        self.pair = {"city":n["city"], "year":n["available_year"],
                     "A":{"action":baseline, "error":None}, "B2":{"pass":"нет видимой задачи"},
                     "C":{"action":alt, "error":None}}
        a.verify_pair(self.pair)

    def test_stale_probe_cannot_enter_a_new_series(self):
        p = self.pair["C"]["action"]
        p["method"] = p["method"].replace("До/после: две партии.", "Один заказ против обычного.")
        with self.assertRaisesRegex(ValueError, "wrong pilot unit"):
            a.verify_pair(self.pair)

    def test_wrong_city_year_or_cut_safeguard(self):
        for k, v in (("city","kyiv"),("year",1900)):
            with self.assertRaises(ValueError):
                a.verify_pair(dict(self.pair, **{k:v}))
        p = self.pair["C"]["action"]
        p["method"] = p["method"][:-1]
        with self.assertRaises(ValueError):
            a.verify_pair(self.pair)

    def test_invite_parent_and_abstentions_not_fabricated(self):
        for side, key in (("A", "parent"),("C", "invite")):
            data = copy.deepcopy(self.pair)
            data[side]["action"][key] = 123
            with self.assertRaises(ValueError):
                a.verify_pair(data)
        self.assertFalse(a.accepted(self.pair, "B2"))
        self.pair["C"]["pass"] = "нет"
        with self.assertRaises(ValueError):
            a.verify_pair(self.pair)

    def test_titles_and_frames_cannot_multiply_one_change(self):
        p = self.pair["C"]["action"]
        items = [dict(p, title=str(i), method=p["method"].replace("До/после", f"Проверка {i}")) for i in range(40)]
        stats = a.scaled({k:{1:items} for k in a.ARMS})
        for row in stats["scores"].values():
            self.assertEqual((row["n"], row["pairs"], row["broad"]),(40,1,1))

    def test_no_hidden_zero_volume_world(self):
        with self.assertRaises(ValueError):
            a.scaled({k:{1:[]} for k in a.ARMS})


if __name__ == "__main__":
    unittest.main()
