"""Офлайн: полный каталог и намеренно испорченные копии."""
import json
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_initiative_atlas as atlas


def invoke(*args):
    return subprocess.run([sys.executable, "-I", "-S", atlas.__file__, *args],
                          capture_output=True, encoding="utf-8", check=False)


class Selection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = atlas.validate()

    def test_merged_baseline(self):
        self.assertEqual(105, len(self.rows))
        self.assertEqual(43, len({r["source_id"] for r in self.rows}))
        self.assertEqual(75, len(atlas.select(self.rows, None, 2019)))
        original = atlas.base.validate(atlas.base.CATALOG)
        self.assertEqual(original, self.rows[:65])

    def test_first_of_january(self):
        for year, counts in [(2018, [4, 0, 5, 2]), (2019, [5, 8, 8, 6]),
                             (2020, [8, 10, 8, 7]), (2025, [10, 10, 10, 10])]:
            with self.subTest(year=year):
                visible = atlas.select(self.rows, None, year)
                by_city = Counter(row["city"] for row in visible)
                self.assertEqual(counts, [by_city[c] for c in ("lviv", "prague", "istanbul", "tbilisi")])

    def test_older_observation_published_later(self):
        def contains(year):
            return any(r["id"] == "lviv.hostel-quiet" for r in atlas.select(self.rows, "lviv", year))

        self.assertFalse(contains(2019))  # данные за 2018-й, выпуск в мае 2019-го
        self.assertTrue(contains(2020))

    def test_no_fallback(self):
        self.assertTrue(atlas.select(self.rows, "kyiv", 2019))
        self.assertEqual([], atlas.select(self.rows, "lisbon", 2019))
        self.assertEqual([], atlas.select(self.rows, "absent", 2019))
        result = invoke("--city", "prague", "--year", "2018")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("задач 0", result.stdout)
        self.assertNotIn("kyiv.", result.stdout)
        self.assertNotIn("prague.", result.stdout)

    def test_year_bounds(self):
        for year in ("0", "10000"):
            self.assertEqual(2, invoke("--year", year).returncode)


class DamagedCatalog(unittest.TestCase):
    def setUp(self):
        self.rows = [json.loads(line) for line in
                     (atlas.ATLAS / "needs.jsonl").read_text("utf-8").splitlines()]
        self.sources = atlas.read_json(atlas.ATLAS, "sources.json")
        self.table = atlas.read_json(atlas.ATLAS, "evidence.json")
        self.row = self.rows[0]
        self.item = self.row["id"]

    def write_copy(self, folder):
        lines = "".join(json.dumps(r) + "\n" for r in self.rows)
        (folder / "needs.jsonl").write_text(lines, encoding="utf-8")
        for filename, data in (("sources.json", self.sources), ("evidence.json", self.table)):
            (folder / filename).write_text(json.dumps(data), encoding="utf-8")

    def reject(self, pattern):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.write_copy(folder)
            with self.assertRaisesRegex(ValueError, pattern):
                atlas.validate(folder)

    def test_collision_with_original_id(self):
        self.row["id"] = "kyiv.central-walk"
        self.reject("duplicate id")

    def test_collision_with_original_source(self):
        self.sources[0]["id"] = "worldbank-kyiv-2016"
        self.reject("duplicate source id")

    def test_disguised_copy_of_original(self):
        first = (atlas.base.CATALOG / "needs.jsonl").read_text("utf-8").splitlines()[0]
        self.row["problem"] = json.loads(first)["problem"].upper() + "!"
        self.reject("near-duplicate problem")

    def test_near_identical_signal(self):
        self.rows[1]["signal"] = self.row["signal"] + " Важно."
        self.reject("near-duplicate signal")

    def test_wrong_city(self):
        self.row["city"] = "istanbul"
        self.reject("city prefix")

    def test_wrong_source_city(self):
        self.sources[0]["cities"] = ["kyiv"]
        self.reject("does not cover")

    def test_lost_citation(self):
        del self.sources[0]["evidence"][self.item]
        self.reject("missing source or evidence")

    def test_invalid_url(self):
        self.sources[0]["url"] = "https://user@invalid.example:65536/test"
        self.reject("invalid HTTPS URL")

    def test_skill_not_in_life(self):
        self.row["game"]["skills"] = ["not_a_subject"]
        self.reject("unknown key")

    def test_non_integer_year(self):
        self.row["available_year"] = float(self.row["available_year"])
        self.reject("available_year")

    def test_future_leak(self):
        self.row["available_year"] -= 1
        self.reject("available_year")

    def test_long_problem(self):
        self.row["problem"] = "я" * 181
        self.reject("180")

    def test_lost_unit_row(self):
        del self.table[self.item]
        self.reject("evidence.json")

    def test_date_order(self):
        published = "2018-06-01"
        for period, checked in [("2018-06-02", "2018-06-02"), ("2018", "2018-05-31"),
                                ("2018-02-29", published), ("2018-W01-1", published),
                                ("2018-06", (date.today() + timedelta(days=1)).isoformat())]:
            with self.subTest(period=period, checked=checked), self.assertRaises(ValueError):
                atlas.check_dates({"basis": "data", "period": period, "checked": checked},
                                  published, self.item)

    def test_report_not_fieldwork(self):
        meta = self.table[self.item]
        meta.update(period="2015", basis="report")
        with self.assertRaisesRegex(ValueError, "датой выпуска"):
            atlas.check_dates(meta, "2016-11-17", self.item)

    def test_document_fragment_is_not_a_second_source(self):
        self.sources[1]["url"] = self.sources[0]["url"] + "#page=2"
        self.reject("повтор URL")

    def test_unrelated_city_added_to_source(self):
        self.sources[0]["cities"].append("prague")
        self.reject("города источника")

    def test_duplicate_evidence_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "evidence.json").write_text('{"a": 1, "a": 2}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
                atlas.read_json(folder, "evidence.json")

    def test_year_filter_cannot_hide_broken_future_data(self):
        self.rows[-1]["game"]["skills"] = ["unknown_skill"]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.write_copy(folder)
            result = invoke(folder, "--city", "lviv", "--year", "2019")
            self.assertEqual(1, result.returncode)
            self.assertIn("unknown_skill", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual("", result.stdout)

    def test_method_includes_separator(self):
        self.row["game"].update(check="А" * 120, constraints="Б" * 119)
        atlas.check_lengths(self.row)
        self.row["game"]["constraints"] += "В"
        with self.assertRaisesRegex(ValueError, "method"):
            atlas.check_lengths(self.row)

    def test_long_title(self):
        self.row["audience"] = "я" * 50
        with self.assertRaisesRegex(ValueError, "title"):
            atlas.check_lengths(self.row)


if __name__ == "__main__":
    unittest.main()
