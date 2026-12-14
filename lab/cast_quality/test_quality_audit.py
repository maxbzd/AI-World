"""Независимые контрпримеры и проверка слепой ручной разметки."""

import json
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from dataclasses import replace
from pathlib import Path

from .cards import ROOT, TURNS
from .compare import MAX_LINE_BYTES, PROTOCOL, compare, fingerprint, read_rows
from .fixtures import example
from .review import sheets
from .scoring import evaluate
from .test_cast_quality import BATCH, altered, snapshot


def biography(key, sentence):
    return {"portrait.biography": snapshot(BATCH[key])["portrait"]["biography"] + " " + sentence}


class LanguageAudit(unittest.TestCase):
    def test_negative_is_not_a_fact_and_relative_is_not_a_neighbour(self):
        relatives = "portrait.relationships.family_members"
        for line in ("Остап не її брат.", "Брат Іван і сусід Остап.", "Не брат, а друг Остап."):
            self.assertIn("detail:" + relatives, altered("v04.text", {relatives: [line]})["errors"])
        for line in ("Брат Остап", "Остап, її брат", "Не лише брат Остап, а й колега"):
            self.assertTrue(altered("v04.text", {relatives: [line]})["ok"], line)
        for v in (["2004: не отримала диплом", "2014: переїзд"],
                  ["2004: диплом", "2014: переїзд так і не відбувся"]):
            r = altered("v02.voice", {TURNS: v})
            self.assertFalse(r["ok"], v)
            self.assertTrue({"event:2004", "event:2014"}.intersection(r["errors"]))
        for year in (1700, 2200):
            self.assertIn("history:chronology", altered("v01.text", {
                TURNS: [f"{year}: первый день в мастерской"]
            })["errors"])
        job = "portrait.history.career"
        self.assertIn("detail:" + job, altered("v10.text", {
            job: "Он не собиратель тишины."
        })["errors"])

    def test_history_other_people_and_address_negation_are_not_contradictions(self):
        for key, sentence in (
            ("v01.text", "В 2014 году ей 29 лет; она начинает собирать чертежи."),
            ("v04.voice", "Її брат живе у Києві, йому 22 роки."),
            ("v02.text", "Тепер не живе у Києві. Майстерня у Львові."),
            ("v01.text", "Сейчас 15 лет живёт в Киеве. Её коллега родилась в 2006."),
        ):
            self.assertTrue(altered(key, biography(key, sentence))["ok"], sentence)
        for key, field, proposed, code in (
            ("v01.text", "portrait.biography", "Сейчас ей 38 лет.", "bio:age"),
            ("v02.text", "portrait.biography", "Зараз вона живе у Києві.", "bio:city"),
            ("v10.text", "portrait.essence", "Мне 38 лет. Каждый день слушаю уличные шумы.", "essence:age"),
            ("v01.text", "portrait.biography", "Вера Шум родилась в 1980.", "bio:birth"),
        ):
            self.assertIn(code, altered(key, {field: proposed})["errors"], proposed)

    def test_amount_units_signs_and_pay_period(self):
        for key, sentence, error in (
            ("v03.text", "На руках 800 ₺.", "money:currency"),
            ("v03.text", "Накопления 800 CZK.", "money:currency"),
            ("v03.text", "На руках TRY 800.", "money:currency"),
            ("v03.text", "Готівка −800 ₴.", "money:cash"),
            ("v03.text", "Заощадження: 8 000,50 UAH.", "money:cash"),
            ("v05.text", "Зарплата 8400 грн в год.", "money:period"),
            ("v11.text", "Оклад: 11,700.00 ₴ на рік.", "money:period"),
        ):
            self.assertIn(error, altered(key, biography(key, sentence))["errors"], sentence)
        for key, sentence in (
            ("v01.text", "На руках ₴ 370."),
            ("v03.text", "Купив книгу за 800 ₺. На руках UAH 800,00."),
            ("v05.text", "Зарплата 8.400,00 ₴ на місяць."),
            ("v11.text", "Оклад: 11700; готівка 45,00 гривень."),
        ):
            self.assertTrue(altered(key, biography(key, sentence))["ok"], sentence)

    def test_reply_needs_its_own_topic_and_cannot_invent_a_banned_fact(self):
        for key, reply, error in (
            ("v01.edit2", "Понимаешь? С зарплатой я уже решил.", "clarification:question"),
            ("v08.voice", "Под покровом ночи тайно играет Моцарта.", "forbidden:reply"),
            ("v01.edit1", "Теперь она живёт во Львове.", "reply:city"),
            ("v06.voice", "На руках 5000 гривен.", "unclear:cash"),
        ):
            case = BATCH[key]
            r = evaluate(case, example(case) | {"reply": reply})
            self.assertIn(error, r["errors"], reply)
        case = BATCH["v08.text"]
        self.assertTrue(evaluate(case, example(case) | {"reply": "Не добавляю секреты."})["ok"])
        case = BATCH["v01.edit2"]
        self.assertTrue(evaluate(case, example(case) | {"reply": "Какую зарплату — 9000 или 12000?"})["ok"])
        case = BATCH["v12.edit2"]
        self.assertTrue(evaluate(case, example(case) | {"reply": "Обрати кур’єра?"})["ok"])


class FormatAndReviewAudit(unittest.TestCase):
    def test_benchmark_fingerprint_detects_changes_without_order_dependence(self):
        sig = fingerprint(BATCH)
        self.assertEqual(sig, fingerprint(dict(reversed(BATCH.items()))))
        self.assertNotEqual(sig, fingerprint(BATCH | {
            "v01.text": replace(BATCH["v01.text"], message="Совсем другое задание")
        }))
        self.assertNotEqual(sig, fingerprint({k: c for k, c in BATCH.items() if c.split == "dev"}))

    def test_both_export_formats_checked_for_all_prompts(self):
        a = {k: example(c, shape="card") for k, c in BATCH.items()}
        b = {k: example(c, shape="changes") for k, c in BATCH.items()}
        report = compare(BATCH, a, b)
        self.assertEqual(report["protocol"], PROTOCOL)
        self.assertEqual(len(report["rows"]), 48)
        for r in report["rows"]:
            self.assertTrue(r["A"]["ok"], r)
            self.assertEqual(r["A"], r["B"])
        for shape in ("card", "changes", "mixed"):
            bad = {k: example(c, damaged=True, shape=shape) for k, c in BATCH.items()}
            self.assertEqual(sum(not evaluate(c, bad[k])["ok"] for k, c in BATCH.items()), 16)

    def test_review_separates_key_and_balances_positions(self):
        a = {k: example(c, shape="card") for k, c in BATCH.items()}
        b = {k: example(c, damaged=True) for k, c in BATCH.items()}
        b["v01.text"] = b["v01.text"] | {"changes": {}, "reply": "Ответ с ошибкой формы."}
        records, key = sheets(BATCH, a, b, "private-review-test-1")
        self.assertEqual(len(records), 48)
        self.assertEqual((records, key), sheets(dict(reversed(BATCH.items())), a, b, "private-review-test-1"))
        self.assertNotEqual(key, sheets(BATCH, a, b, "private-review-test-2")[1])
        positions = Counter()
        ids = set()
        for packet in records:
            self.assertEqual(set(packet), {"input", "left", "right", "rate_text"})
            ident = packet["input"]["id"]
            ids.add(ident)
            case = BATCH[ident]
            side = key["left"][ident]
            positions[case.split, case.mode, case.lang, side] += 1
            self.assertNotIn("artificial", packet["left"])
            self.assertNotIn("artificial", packet["right"])
            self.assertNotIn("errors", packet["left"])
            self.assertNotIn("errors", packet["right"])
            self.assertEqual(packet["rate_text"], case.mode == "create" or ident in {"v05.edit2", "v11.edit2"})
            if ident == "v01.text":
                left_a = side == "A"
                self.assertEqual(packet["left" if left_a else "right"]["card"], snapshot(case))
                self.assertEqual(packet["right" if left_a else "left"]["reply"], "Ответ с ошибкой формы.")
                self.assertIsNone(packet["right" if left_a else "left"]["card"])
        self.assertEqual(ids, BATCH.keys())
        self.assertEqual(set(positions.values()), {3})

    def test_review_cli_validates_input_and_never_overwrites_key(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            a, b, key = (base / x for x in ("a.jsonl", "b.jsonl", "key.json"))
            dev = {k: c for k, c in BATCH.items() if c.split == "dev"}
            for path, damaged in ((a, False), (b, True)):
                path.write_text("\n".join(json.dumps(example(c, damaged)) for c in dev.values()),
                                encoding="utf-8")
            cmd = [sys.executable, "-B", "-m", "lab.cast_quality", "review", a, b,
                   "--split", "dev", "--seed", "private-review-test", "--key-file", key]
            good = subprocess.run(cmd, cwd=ROOT, capture_output=True, encoding="utf-8", check=True)
            safe = key.read_bytes()
            self.assertEqual(set(json.loads(safe)["left"]), dev.keys())
            self.assertEqual(len(good.stdout.splitlines()), 24)
            self.assertNotIn("private-review-test", good.stdout)
            self.assertNotIn("artificial", good.stdout)
            self.assertEqual(subprocess.run(cmd, cwd=ROOT, capture_output=True).returncode, 2)
            self.assertEqual(key.read_bytes(), safe)
            self.assertFalse(subprocess.run(cmd + ["--split", "control"], cwd=ROOT,
                                            capture_output=True).stdout)
            self.assertEqual(key.read_bytes(), safe)

    def test_oversized_record_reports_path_and_does_not_truncate(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "oversized.jsonl"
            path.write_bytes(b"x" * (MAX_LINE_BYTES + 1))
            with self.assertRaisesRegex(ValueError, "oversized.jsonl:1: .*1 МиБ"):
                read_rows(path, BATCH)
