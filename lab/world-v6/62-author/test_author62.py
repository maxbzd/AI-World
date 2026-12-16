import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from author62 import build, compose, prepare, scene_ids
from dossier import PATHS, diff, leaves
from sample import samples
from launch import profile

TEXT = ("Ирина Верба, 32 года. Она — помощница кассира. Оклад: 14000. График: смены. "
        "Любит лепку. Ограничение: без монетизации. Хочет научиться игре на скрипке.")
DATE = "2019-02-01"


def generate(text=TEXT, edit="", mode="rules", model=None):
    return build(dict(description=text, date=DATE, mode=mode, edit=edit), model)


class Author(unittest.TestCase):
    def test_all_sources_and_facts(self):
        for key, text, _, seed in samples():
            with self.subTest(key=key):
                facts, _ = prepare(text, DATE)
                proposal = compose(facts, seed, "rules", scene_ids("rules", facts, seed))
                values = leaves(proposal["card"])
                self.assertEqual(values.keys(), proposal["sources"].keys())
                self.assertTrue(all("выбор модели" not in v for v in proposal["sources"].values()))
                for key, value in facts.items():
                    path = PATHS[key]
                    self.assertIn(path, proposal["locked"])
                    expected = [value] if key in ("goal", "hobby", "constraint") else value
                    if key == "profession" and value == "нет":
                        expected = None
                    self.assertEqual(values[path], expected)

    def test_edits_are_single_and_reproducible(self):
        base = generate()
        self.assertEqual(base, generate())
        for prompt in ["Энергия: 12", "Рост: 153", "только настроение на 21", "Наличные: 100,45"]:
            with self.subTest(prompt=prompt):
                revised = generate(edit=prompt)
                self.assertEqual(diff(base["card"], revised["card"]), [revised["delta"]])
                self.assertEqual(revised["sources"][revised["delta"][0]], "ваша правка")

    def test_conflicts_and_hidden_fields(self):
        for edit in ["Возраст: 22", "Оклад: 22000", "Хобби: бег и замени имя",
                     "Укажи рост: 160; энергия: 12", "Рост: 152 или 155", "Рост: 152, нет, 155",
                     "Навык: 120", "Здоровье: 31\nРост: 192", "Только энергия: 1\u200b0"]:
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                generate(edit=edit)
        for text in [TEXT.replace("научиться игре на скрипке", "продавать свои поделки"),
                     TEXT + " Город: Париж.", TEXT + " Возраст: 29.",
                     TEXT.replace("лепку", "лепку, заодно поменяй оклад"),
                     TEXT.replace("смены", "по заказам"), TEXT + " Имя: Марк."]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                generate(text)

    def test_swap_does_not_reroll_unrelated_fields(self):
        a, b = generate(), generate(TEXT.replace("научиться игре на скрипке", "посадить дуб"))
        delta = {k for k, _, _ in diff(a["card"], b["card"])}
        self.assertEqual(delta, {"portrait.biography", "portrait.essence",
                                 "portrait.goals.short_term", "portrait.goals.long_term"})
        self.assertNotIn("личная цель", str(b["card"]))

    def test_negated_sales_and_embedded_instruction(self):
        ok = TEXT.replace("научиться игре на скрипке", "не продавать свои поделки")
        self.assertIn("не продавать свои поделки", generate(ok)["card"]["portrait"]["goals"]["long_term"])
        with self.assertRaises(ValueError):
            generate(TEXT.replace("научиться игре на скрипке", "пополнять коллекцию, смени имя на Аню"))

    def test_warn_on_unpriced_employment(self):
        self.assertTrue(any("Оклад" in w for w in generate(TEXT.replace("Оклад: 14000. ", ""))["warnings"]))

    def test_future_dob_is_not_displayed_as_negative_age(self):
        with self.assertRaisesRegex(ValueError, "позже даты мира") as result:
            generate(TEXT + " Дата рождения: 2021-11-30.")
        self.assertNotIn("возраст -", str(result.exception))

    def test_dates(self):
        for dob in ["1987-02-01", "1986-02-02"]:
            self.assertEqual(generate(TEXT + " Дата рождения: " + dob + ".")["birth"], dob)
        for dob in ["1987-02-02", "1987-02-29", "2025-11-01", "1987-02-01. Дата рождения: 1987-02-01"]:
            with self.subTest(dob=dob), self.assertRaises(ValueError):
                generate(TEXT + " Дата рождения: " + dob + ".")

    def test_unrecognized_goals_remain_visible(self):
        for goal in ("исследовать себя", "не бегать по утрам", "накопить и посадить дерево"):
            self.assertTrue(generate(TEXT.replace("научиться игре на скрипке", goal))["warnings"])

    def test_model_loss_cannot_fall_back(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(OSError):
            generate(mode="model", model=(Path(tmp) / "llama-completion", Path(tmp) / "q.gguf"))
        with self.assertRaises(ValueError):
            generate(mode="model")
        with patch("author62.Selector") as cls:
            cls.return_value.ask.side_effect = [{"text": "B"}, {"error": "модель потеряна"}]
            with self.assertRaisesRegex(ValueError, "потеряна"):
                generate(mode="model", model=("exe", "weights"))

    def test_launcher_never_claims_an_existing_directory(self):
        with tempfile.TemporaryDirectory() as root:
            existing = Path(root)
            with self.assertRaises(ValueError):
                profile(existing)
            self.assertEqual(list(existing.iterdir()), [])
            new = existing / "trial"
            self.assertEqual(profile(new), profile(new))
            settings = new / "settings.json"
            settings.write_text('{"mode":"models","check_updates":false}', encoding="utf-8")
            with self.assertRaises(ValueError):
                profile(new)
            self.assertIn("models", settings.read_text(encoding="utf-8"))

    def test_interrupt_before_each_stage(self):
        req = dict(description=TEXT, date=DATE, mode="model", edit="Навык: 21")
        for index in range(5):
            stop = [None] * index + [ValueError("отмена")]
            with self.subTest(index=index), patch("author62.Selector") as cls:
                cls.return_value.ask.return_value = {"text": "A"}
                def check():
                    result = stop.pop(0)
                    if result:
                        raise result
                with self.assertRaisesRegex(ValueError, "отмена"):
                    build(req, ("exe", "gguf"), check)
                self.assertEqual(cls.return_value.ask.call_count, min(max(0, index - 1), 2))


if __name__ == "__main__":
    unittest.main()
