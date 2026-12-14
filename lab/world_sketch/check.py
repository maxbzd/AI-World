"""Black-box checks against the CLI. No Python dependencies or model calls."""
import json
import os
from pathlib import Path
import re
import subprocess
import unittest


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TARGET = ROOT / os.environ.get("CARGO_TARGET_DIR", "target")
BINARY = TARGET / "release/examples" / ("world_sketch.exe" if os.name == "nt" else "world_sketch")
KYIV = (HERE / "kyiv.ru.json").read_text(encoding="utf-8")


def run(*args, response=None, error=None):
    cmd = [str(BINARY), *args]
    if response is not None:
        cmd.append("--stdin")
        if not isinstance(response, str):
            response = json.dumps(response, ensure_ascii=False)
    result = subprocess.run(cmd, cwd=ROOT, input=response, capture_output=True,
                            timeout=60, encoding="utf-8")
    if error is None:
        if result.returncode:
            raise AssertionError(result.stderr)
        return result.stdout
    if result.returncode == 0 or error not in result.stderr or "Учебный запуск:" in result.stdout:
        raise AssertionError(f"Ожидали отказ ({error}), получили: {result}")
    return result.stderr


class WorldSketch(unittest.TestCase):
    def check_kyiv(self, text):
        for fact in (
            "Люди: 0 → 5.",
            "#2 Лада Прут ↔ #3 Марк Рута (Друзья) · Дружат со школы.",
            "#5 Лев Клён → #4 Ольга Клён (мать)",
            "«Третий винт» (repair_workshop) · #2: 80000.00 ₴ − 50000.00 ₴ = 30000.00 ₴",
            "«Семейное радио» (repair_workshop) · #4: 80000.00 ₴ − 50000.00 ₴ = 30000.00 ₴",
            "Соперничество задано между людьми",
        ):
            self.assertIn(fact, text)

    def code(self, text):
        match = re.search(r"--approve ([a-f0-9]{16})\s*\Z", text)
        self.assertIsNotNone(match)
        return match[1]

    def test_kyiv_preview_and_month(self):
        text = run()
        self.check_kyiv(text)
        self.assertEqual(run(response=KYIV), text)
        self.assertNotIn("Учебный запуск:", text)
        result = run("--approve", self.code(text))
        self.assertRegex(result, r"Учебный запуск: 2019-02-01 · решений [1-9]\d*")

    def test_wrong_but_valid_owner_and_corrupted_balance_are_detected(self):
        text = run()
        self.check_kyiv(text)
        changed = json.loads(KYIV)
        changed["firms"][0]["owner"] = "@ira"
        wrong_owner = run(response=changed)
        with self.assertRaises(AssertionError):
            self.check_kyiv(wrong_owner)
        with self.assertRaises(AssertionError):
            self.check_kyiv(text.replace("= 30000.00 ₴", "= 30000.01 ₴", 1))
        run("--approve", self.code(text), response=changed, error="Код не от этого")

    def test_existing_people(self):
        text = run("studio")
        self.assertIn("Люди: 2 → 3.", text)
        self.assertIn("~ #1 Марта Гай · биография: «Марта доглядає сімейний архів.» →", text)
        self.assertIn("= #2 Віра Ліс · профиль сохранён", text)
        self.assertIn("#3 Тимко Гай → #1 Марта Гай (мать)", text)
        self.assertIn("#1: 64500.25 ₴ − 20000.00 ₴ = 44500.25 ₴", text)

    def test_incomplete_ownership(self):
        text = run("clarify")
        self.assertIn("Одинаковые имена", text)
        self.assertIn("? Хто відкриває майстерню", text)
        self.assertNotIn("--approve", text)
        run("clarify", "--approve", "yes", error="Нужно ответить")

    def test_invalid_replies(self):
        packet = json.loads(KYIV)
        packet["firms"][1]["owner"] = "Лада Прут"
        run(response=packet, error="Неоднозначная ссылка")
        packet["firms"][1]["owner"] = "@lada"
        run(response=packet, error="30000.00 ₴ − 50000.00 ₴ = -20000.00 ₴ · дефицит")
        packet["add"][3]["age"] = 42
        run(response=packet, error="Родитель должен быть старше хотя бы на 16 лет")


if __name__ == "__main__":
    unittest.main(verbosity=2)
