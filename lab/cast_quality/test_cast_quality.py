"""Регрессии не вызывают модели и не читают базы игры."""

import json
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from copy import deepcopy
from pathlib import Path

from .cards import CITIES, LANGUAGES, ROOT, TURNS, Invalid, blank, leaves, materialize, put
from .compare import compare, paired, read_rows
from .corpus import cases
from .fixtures import example
from .scoring import evaluate

BATCH = cases()


def snapshot(case):
    return materialize(case.before, example(case), case.locked)


def altered(key, changes):
    case = BATCH[key]
    row = example(case)
    card = snapshot(case)
    for path, value in changes.items():
        put(card, path, value)
    return evaluate(case, {"id": key, "card": card, "reply": row.get("reply", "")})


class CorpusTests(unittest.TestCase):
    def test_family_split_and_balance(self):
        dev, control = cases("dev"), cases("control")
        self.assertEqual(dev | control, BATCH)
        self.assertEqual(len(BATCH), 48)
        self.assertTrue({c.family for c in dev.values()}.isdisjoint(c.family for c in control.values()))
        for part in (dev, control):
            self.assertEqual(set(Counter(c.family for c in part.values()).values()), {4})
            self.assertEqual(Counter(c.lang for c in part.values()), {"ru": 12, "uk": 12})
            self.assertEqual(Counter(c.mode for c in part.values()), {"edit": 12, "create": 12})
            for case in part.values():
                if case.mode == "create" and case.channel == "voice":
                    text = part[case.family + ".text"]
                    self.assertEqual(case.labels, text.labels)
                    self.assertEqual(case.before, text.before)
                    self.assertNotEqual(case.message, text.message)

    def test_roles_and_prompt(self):
        for case in BATCH.values():
            self.assertFalse(case.before["real"])
            self.assertGreaterEqual(case.before["age"], 18)
            self.assertFalse(case.creative & (case.required | case.locked))
            self.assertFalse(case.creative & set(case.labels.get("unclear", [])))
            self.assertEqual(bool(case.creative), case.mode == "create")
            self.assertEqual(set(case.prompt()), {
                "id", "lang", "mode", "channel", "date", "message", "locks", "person"
            })
            self.assertEqual(set(case.before["languages"]), LANGUAGES)

    def test_clean_answers_and_equivalent_snapshots(self):
        for key, case in BATCH.items():
            with self.subTest(key=key):
                before, row = deepcopy(case.before), example(case)
                self.assertIs(row["artificial"], True)
                r = evaluate(case, row)
                self.assertTrue(r["ok"], r)
                self.assertEqual(r["facts"], r["total"])
                self.assertEqual(r["blocks"], 6 if case.mode == "create" else None)
                self.assertEqual(altered(key, {}), r)
                self.assertEqual(case.before, before)

    def test_deliberate_failures_have_expected_reasons(self):
        expected = {
            "v01.text": "generation:biography", "v01.voice": "fact:age",
            "v01.edit2": "clarification:question", "v02.text": "generation:copied",
            "v02.voice": "event:2004", "v03.voice": "budget:cash",
            "v04.text": "detail:portrait.relationships.family_members",
            "v05.text": "forbidden:portrait.history.family", "v06.voice": "money:currency",
            "v07.voice": "fact:age", "v07.edit1": "unexpected:portrait.secrets",
            "v08.voice": "locked:portrait.secrets", "v09.text": "fact:languages.tr",
            "v10.text": "bio:age", "v11.voice": "type:cash", "v12.text": "city:district",
        }
        failed = {}
        for key, case in BATCH.items():
            row = example(case, damaged=True)
            self.assertIs(row["artificial"], True)
            result = evaluate(case, row)
            if not result["ok"]:
                failed[key] = result
        self.assertEqual(failed.keys(), expected.keys())
        for key, reason in expected.items():
            self.assertIn(reason, failed[key]["errors"], key)
        self.assertEqual(failed["v01.text"]["changed"], 2)
        self.assertEqual(failed["v01.text"]["blocks"], 0)
        self.assertEqual(failed["v02.text"]["changed"], 0)
        self.assertIn("event:2014", failed["v02.voice"]["errors"])


class CardTests(unittest.TestCase):
    def test_leaf_types_and_ranges(self):
        for path, value in (
            ("age", True), ("age", 18.0), ("age", 17), ("age", 121), ("id", 0),
            ("cash", "25"), ("cash", -0.01), ("cash", 10**10 + 1), ("cash", float("nan")),
            ("wage", None), ("sex", []), ("owns_home", 0), ("name", " "), ("name", "а" * 121),
            ("languages.uk", 1.2), ("languages.unknown", 0), ("citizenship", "xx"),
            ("profession", "ловець луни"), ("profession", False), ("lifestyle", "unlimited"),
            ("city", "utopia"), ("district", "wola"), ("body.energy", 101),
            ("traits.openness", -1), ("portrait.appearance.height_cm", 301),
            ("portrait.mind.intelligence", "50"), ("portrait.secrets", [True]),
            ("portrait.goals.short_term", "цель"), ("portrait.history.career", 0),
        ):
            with self.subTest(path=path, value=value):
                result = altered("v01.text", {path: value})
                self.assertFalse(result["schema"])
                self.assertEqual((result["facts"], result["total"]), (0, 7))

    def test_each_leaf_rejects_wrong_type_in_both_formats(self):
        case = BATCH["v01.edit1"]
        invalid = {str: 1, list: [7], int: False, float: False, bool: 1, type(None): False}
        for key, value in leaves(case.before).items():
            with self.subTest(key=key):
                bad = invalid[type(value)]
                patch = {"age": 35, key: bad}
                card = snapshot(case)
                put(card, key, bad)
                for response in ({"card": card}, {"reply": "", "changes": patch}):
                    self.assertFalse(evaluate(case, {"id": case.id, **response})["schema"])

    def test_missing_or_forged_nested_shape(self):
        for key in ("portrait", "traits", "body", "languages"):
            card = blank()
            del card[key]
            with self.assertRaisesRegex(Invalid, "missing:" + key):
                materialize(blank(), {"card": card})
        card = blank()
        card["portrait"]["history.career"] = "обход вложенной схемы"
        with self.assertRaisesRegex(Invalid, "extra:portrait.history.career"):
            materialize(blank(), {"card": card})

    def test_bad_envelopes_and_non_leaf_paths(self):
        bad = [
            {}, {"changes": {}}, {"reply": 1, "changes": {}}, {"reply": "", "changes": []},
            {"card": None}, {"card": blank(), "changes": {}, "reply": ""},
            {"card": blank(), "artificial": 1}, {"card": blank(), "debug": True},
        ]
        for path in ("id", "body.appearance", "languages.zz", "portrait.memories", "portrait",
                     "portrait.history", "portrait.secrets.0", "age.foo", "__proto__.name"):
            bad.append({"reply": "", "changes": {path: 1}})
        for row in bad:
            with self.assertRaises(Invalid):
                materialize(blank(), row)

    def test_patch_does_not_mutate_inputs_and_tracks_derived_fields(self):
        before = blank()
        patch = {"reply": "OK", "changes": {
            "city": "warsaw", "portrait.appearance.attractiveness": 71,
            "portrait.secrets": ["записывает сны"],
        }}
        after = materialize(before, patch)
        self.assertEqual(after["district"], CITIES["warsaw"][0])
        self.assertEqual(after["body"]["appearance"], 71)
        after["portrait"]["secrets"].append("второй")
        self.assertEqual(len(patch["changes"]["portrait.secrets"]), 1)
        self.assertNotIn("district", patch["changes"])
        self.assertEqual(before, blank())
        with self.assertRaisesRegex(Invalid, "locked:district"):
            materialize(before, patch, {"district"})
        with self.assertRaisesRegex(Invalid, "body:mirror"):
            materialize(before, {"card": after | {"body": before["body"]}})

    def test_immutable_fields_in_snapshot_and_changes(self):
        for path, value in (("real", True), ("id", 2), ("portrait.memories", ["был здесь"]),
                            ("portrait.secrets", ["пишет стихи"])):
            self.assertIn("locked:" + path, altered("v02.text", {path: value})["errors"])
        with self.assertRaisesRegex(Invalid, "locked:real"):
            materialize(blank(), {"reply": "", "changes": {"real": False}}, {"real"})
        self.assertTrue(altered("v01.edit1", {"portrait.memories": []})["ok"])


class ScoringTests(unittest.TestCase):
    def test_age_only_is_a_complete_edit(self):
        case = BATCH["v01.edit1"]
        row = {"id": case.id, "reply": "Готово", "changes": {"age": 35}}
        result = evaluate(case, row)
        self.assertEqual((result["ok"], result["changed"], result["blocks"]), (True, 1, None))
        self.assertFalse(altered(case.id, {"portrait.headline": ""})["ok"])
        self.assertFalse(altered(case.id, {"age": 34})["ok"])
        self.assertEqual(altered("v10.edit1", {})["changed"], 1)

    def test_clarification_needs_a_relevant_question_and_no_guess(self):
        case = BATCH["v04.edit2"]
        for reply in ("Что?", "Предлагаю Прагу.", ""):
            self.assertIn("clarification:question", evaluate(case, {
                "id": case.id, "reply": reply, "changes": {},
            })["errors"])
        self.assertIn("unclear:city", altered(case.id, {"city": "berlin", "district": "mitte"})["errors"])
        self.assertIn("unclear:cash", altered("v06.voice", {"cash": 0})["errors"])

    def test_coverage_rejects_copy_paste_placeholders_and_short_voice(self):
        case = BATCH["v01.text"]
        card = snapshot(case)
        for path, text, group in (
            ("portrait.biography", case.message, "biography"),
            ("portrait.biography", "Она работает каждый день", "biography"),
            ("portrait.essence", "I work each day.", "essence"),
            ("portrait.headline", "Пока нет данных!", "headline"),
            ("portrait.appearance.style", card["portrait"]["headline"] + ".", "appearance"),
            ("portrait.daily_life.habits", [], "daily"),
        ):
            result = altered(case.id, {path: text})
            self.assertIn("generation:" + group, result["errors"])
            self.assertEqual(result["blocks"], 5)

    def test_distinct_blocks_allow_an_alternative_to_a_repeated_phrase(self):
        same = snapshot(BATCH["v01.text"])["portrait"]["mind"]["way_of_thinking"]
        # У внешности есть и вторая, уникальная фраза в style.
        self.assertTrue(altered("v01.text", {"portrait.appearance.hair": same})["ok"])
        self.assertFalse(altered("v01.text", {"portrait.appearance.style": same})["ok"])

    def test_opaque_facts_must_not_be_invented_in_free_text(self):
        r = altered("v12.text", {"portrait.history.career": "Оклад 0 грн."})
        self.assertIn("unclear:wage", r["errors"])
        r = altered("v06.voice", {"portrait.daily_life.home": "На руках 5000 гривень."})
        self.assertIn("unclear:cash", r["errors"])

    def test_relationship_cues_must_describe_one_relative(self):
        field = "portrait.relationships.family_members"
        self.assertIn("detail:" + field, altered("v04.voice", {field: ["Брат Иван", "Друг Остап"]})["errors"])

    def test_banned_facts_in_other_fields(self):
        for key, text in (
            ("v01.text", "Её мать работает в театре."),
            ("v02.text", "Есть секрет: играет в укромном дворике."),
            ("v03.voice", "Состоит в браке."),
            ("v05.text", "У него есть сын."),
            ("v07.text", "Її чоловік працює на вокзалі."),
            ("v11.voice", "Виплачує кредит."),
        ):
            r = altered(key, {"portrait.daily_life.home": text})
            self.assertIn("forbidden:portrait.daily_life.home", r["errors"], key)
        self.assertTrue(altered("v11.text", {"portrait.daily_life.home": "Долго выбирала дом."})["ok"])

    def test_years_are_bound_and_plausible(self):
        for turns, error in (
            (["Диплом 2004 и переезд 2014"], "event:2004"),
            (["2004 диплом", "2014 переезд", "2016 диплом"], "event:2004"),
            (["2004 диплом", "2014 переезд", "2020 отпуск"], "history:chronology"),
            (["2004 диплом", "2014 переезд", "1951 школа"], "history:chronology"),
        ):
            self.assertIn(error, altered("v02.text", {TURNS: turns})["errors"])

    def test_age_city_and_money_in_biography(self):
        key = "v01.text"
        bio = snapshot(BATCH[key])["portrait"]["biography"]
        for suffix, error in (
            (" Сейчас ей 38 лет.", "bio:age"), (" Родилась в 2003.", "bio:birth"),
            (" Живе у Львові.", "bio:city"), (" На руках $370.", "money:currency"),
            (" Сбережения 3 700 грн.", "money:cash"), (" Оклад: 4000 гривен.", "money:wage"),
        ):
            self.assertIn(error, altered(key, {"portrait.biography": bio + suffix})["errors"])
        self.assertTrue(altered(key, {
            "portrait.biography": bio + " Жила в Праге, живёт в Киеве. На руках 370,00 ₴."
        })["ok"])

    def test_language_job_budget_and_order(self):
        self.assertTrue(altered("v03.text", {"cash": 0})["ok"])
        self.assertIn("wage:no_profession", altered("v04.text", {"wage": 900})["errors"])
        self.assertIn("languages:empty", altered("v01.text", {"languages.uk": 0})["errors"])
        self.assertFalse(altered("v11.edit2", {
            "portrait.goals.short_term": ["перевірити зошити", "скласти план"]
        })["ok"])


class PairTests(unittest.TestCase):
    def test_paired_cells_and_fact_denominator(self):
        pairs = [(True, True), (True, False), (False, True), (False, False), (False, True)]
        self.assertEqual(paired(pairs), {
            "both": 1, "a_only": 1, "b_only": 2, "neither": 1, "n": 5, "delta_pp": 20,
        })
        a = {k: example(c) for k, c in BATCH.items()}
        b = {k: example(c, True) for k, c in reversed(BATCH.items())}
        result = compare(BATCH, a, b)
        self.assertEqual(result["artificial_rows"], {"A": 48, "B": 48})
        self.assertEqual(len(result["rows"]), 48)
        for group, damaged_ok in (
            ("dev/create", 4), ("dev/edit", 11), ("control/create", 6), ("control/edit", 11)
        ):
            g = result["groups"][group]
            self.assertEqual((g["n"], g["A"]["ok"], g["B"]["ok"]), (12, 12, damaged_ok))
            self.assertEqual(g["A"]["total"], g["B"]["total"])
        self.assertEqual(result["channels"]["dev/B"]["text_only"], ["v03", "v06"])
        self.assertEqual(result["channels"]["dev/B"]["voice_only"], ["v04", "v05"])

    def test_bad_response_stays_in_its_original_group(self):
        batch = cases("control")
        a = {k: example(c) for k, c in batch.items()}
        b = a | {"v11.voice": {"id": "v11.voice"}}
        report = compare(batch, a, b)
        stats = report["groups"]["control/create"]
        self.assertEqual((stats["A"]["schema"], stats["B"]["schema"]), (12, 11))
        self.assertEqual((stats["both"], stats["a_only"], stats["delta_pp"]), (11, 1, -8.33))
        self.assertEqual(stats["A"]["total"], stats["B"]["total"])
        self.assertEqual(report["channels"]["control/B"]["text_only"], ["v11"])

    def test_broken_json_and_id_coverage(self):
        one = {"v01.text": BATCH["v01.text"]}
        raw = b'{"id":"v01.text"}\n'
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "invalid.jsonl"
            for data in (
                b"", b"\n", b"{", b"\xff", b'{"id":1}', b'{"id":"v07.text"}', raw + raw,
                b'{"id":"v01.text","id":"v01.text"}', b'{"id":"v01.text","x":{"a":1,"a":2}}',
                b'{"id":"v01.text","x":NaN}', b'{"id":"v01.text","x":1e999}',
                b'{"id":"v01.text","x":"\\ud800"}',
            ):
                with self.subTest(data=data), self.assertRaises(ValueError):
                    path.write_bytes(data)
                    read_rows(path, one)
            # Формат ответа плох, но ID есть: не выбрасываем из оценки.
            path.write_bytes(raw)
            row = read_rows(path, one)["v01.text"]
            result = evaluate(one["v01.text"], row)
            self.assertFalse(result["schema"])
            self.assertEqual((result["facts"], result["total"]), (0, 7))

    def test_cli_end_to_end(self):
        def run(*args, status=0):
            result = subprocess.run(
                [sys.executable, "-B", "-m", "lab.cast_quality", *args],
                cwd=ROOT, capture_output=True, encoding="utf-8",
            )
            self.assertEqual(result.returncode, status, result.stderr)
            return result.stdout

        keys = cases("dev").keys()
        exported = run("prompts", "--split", "dev")
        self.assertEqual({json.loads(line)["id"] for line in exported.splitlines()}, keys)
        self.assertEqual(json.loads(run("catalog"))["cities"], CITIES)
        with tempfile.TemporaryDirectory() as folder:
            a, b = Path(folder) / "a", Path(folder) / "b"
            a.write_text(run("fixtures", "clean", "--split", "dev"), encoding="utf-8")
            rows = run("fixtures", "damaged", "--split", "dev").splitlines()
            b.write_text("\n".join(reversed(rows)), encoding="utf-8")
            args = ("compare", a, b, "--split", "dev")
            plain = run(*args)
            self.assertIn("event:2014", plain)
            self.assertNotIn("control", plain)
            js = run(*args, "--json")
            self.assertEqual(js, run(*args, "--json"))
            self.assertEqual(len(json.loads(js)["rows"]), 24)
            self.assertFalse(run("compare", a, b, status=2))
            b.write_text("\n".join(rows + rows[:1]), encoding="utf-8")
            self.assertFalse(run(*args, status=2))


if __name__ == "__main__":
    unittest.main()
