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
        cls.catalog = atlas.validate()
        cls.rows = cls.catalog.rows

    def test_merged_baseline(self):
        self.assertEqual(107, len(self.rows))
        self.assertEqual(45, len({r["source_id"] for r in self.rows}))
        self.assertEqual(42, len(self.catalog.evidence))
        self.assertEqual(76, len(atlas.select(self.rows, None, 2019)))
        original = atlas.base.validate(atlas.base.CATALOG)
        self.assertEqual(original, self.rows[:65])

    def test_first_of_january(self):
        for year, counts in [(2018, [5, 0, 5, 2]), (2019, [6, 8, 8, 6]),
                             (2020, [9, 11, 8, 7]), (2025, [11, 11, 10, 10])]:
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

    def test_pool_for_every_publication_boundary(self):
        for row in self.rows:
            item, city, year = row["id"], row["city"], row["available_year"]
            with self.subTest(item=item):
                before = {r["id"] for r in atlas.select(self.rows, city, year - 1)}
                after = {r["id"] for r in atlas.select(self.rows, city, year)}
                self.assertNotIn(item, before)
                self.assertIn(item, after)
                self.assertLess(before, after)

    def test_safe_json_pool(self):
        command = ("--pool-json", "--city", "lviv", "--year", "2019")
        result = invoke(*command)
        self.assertEqual(0, result.returncode, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(6, len(data))
        self.assertEqual(sorted(row["id"] for row in data), [row["id"] for row in data])
        self.assertEqual({"lviv"}, {row["city"] for row in data})
        self.assertTrue(all(row["available_year"] <= 2019 for row in data))
        self.assertNotIn("lviv.hostel-quiet", result.stdout)
        for row in data:
            self.assertEqual({"id", "city", "topic", "available_year", "problem", "audience", "game"},
                             set(row))
            self.assertEqual({"visible_when", "skills", "constraints", "check"}, set(row["game"]))

    def test_json_missing_city_is_empty_not_kyiv(self):
        result = invoke("--pool-json", "--city", "lisbon", "--year", "2019")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual([], json.loads(result.stdout))

    def test_json_pool_requires_both_gates(self):
        for flag in (("--city", "prague"), ("--year", "2020"), ()):
            result = invoke("--pool-json", *flag)
            self.assertEqual(2, result.returncode)
            self.assertEqual("", result.stdout)

    def test_editor_evidence_separate_from_pool(self):
        result = invoke("--inspect", "lviv.public-toilets")
        self.assertEqual(0, result.returncode, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual("lviv-life-survey", data["source"]["id"])
        self.assertEqual("2017-06..2017-07", data["period"])
        self.assertEqual("2017-12", data["source"]["published"])
        self.assertEqual("measurement", data["kind"])
        self.assertIn("1,95", data["fact"])
        self.assertIn("с. 16", data["locator"])
        self.assertNotIn("game", data)
        self.assertEqual(2, invoke("--inspect", "lviv.public-toilets", "--year", "2017").returncode)
        self.assertEqual(2, invoke("--inspect", "lviv.public-toilets", "--pool-json").returncode)
        self.assertEqual(1, invoke("--inspect", "kyiv.central-walk").returncode)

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

    def test_data_range_must_fit_publication(self):
        cases = [("2018", "2018-06-01"), ("2018-06", "2018-06-01"),
                 ("2016..2018", "2018-06-01"), ("2018..2017", "2018-12-31"),
                 ("2018-02-29..2018-03-01", "2018-06-01"), ("2018-12-31", "2018-12")]
        for period, published in cases:
            with self.subTest(period=period, published=published), self.assertRaises(ValueError):
                atlas.check_dates({"period": period, "checked": "2020-01-01", "basis": "data"},
                                  published, self.item)
        for period, published in [("2016-02-29", "2016-03-01"), ("2017-06..2017-07", "2017-12"),
                                  ("2018", "2018-12-31"), ("2018-11", "2018-12")]:
            with self.subTest(period=period, published=published):
                atlas.check_dates({"period": period, "checked": "2020-01-01", "basis": "data"},
                                  published, self.item)

    def test_report_with_month_precision_does_not_claim_month_of_measurements(self):
        published = "2019-10"
        meta = {"period": "2019-10", "basis": "report", "checked": "2020-01-01"}
        atlas.check_dates(meta, published, self.item)
        meta["basis"] = "data"
        with self.assertRaisesRegex(ValueError, "период данных закончился"):
            atlas.check_dates(meta, published, self.item)

    def test_report_range_rejected_even_with_matching_start(self):
        meta = self.table[self.item]
        meta.update(period="2016-11-17..2016-11-17", basis="report")
        with self.assertRaisesRegex(ValueError, "датой выпуска"):
            atlas.check_dates(meta, self.sources[0]["published"], self.item)

    def test_wrong_evidence_kind(self):
        self.table[self.item]["kind"] = "certainty"
        self.reject("тип доказательства")

    def test_scope_not_empty(self):
        self.table[self.item]["scope"] = "  "
        self.reject("trimmed text")

    def test_report_not_fieldwork(self):
        meta = self.table[self.item]
        meta.update(period="2015", basis="report")
        with self.assertRaisesRegex(ValueError, "датой выпуска"):
            atlas.check_dates(meta, "2016-11-17", self.item)

    def test_document_fragment_is_not_a_second_source(self):
        self.sources[1]["url"] = self.sources[0]["url"] + "#page=2"
        self.reject("повтор URL")

    def test_url_alias_is_not_a_second_source(self):
        source = self.sources[0]["url"]
        alias = source.replace("www.ebrd.com", "WWW.EBRD.com:443", 1).replace("/lviv-", "/%6cviv-", 1)
        self.sources[1]["url"] = alias + "?utm_source=test#page=2"
        self.reject("повтор URL")

    def test_keep_query_document_ids(self):
        root = "https://example.com/file"
        self.assertEqual(atlas.document(root + "?version=1&lang=cs"),
                         atlas.document(root + "?lang=cs&utm_source=test&version=1"))
        self.assertNotEqual(atlas.document(root + "?version=1"), atlas.document(root + "?version=2"))
        self.assertNotEqual(atlas.document(root + "?id=1&id=2"), atlas.document(root + "?id=2&id=1"))

    def test_same_publication_on_another_url(self):
        original = self.sources[0]
        self.sources[1].update(publisher=original["publisher"], title=original["title"],
                               published=original["published"])
        for row in self.rows:
            if row["source_id"] == self.sources[1]["id"]:
                row["available_year"] = int(original["published"][:4]) + 1
                self.table[row["id"]].update(period="2016-11", basis="report")
        self.reject("повтор названия и даты")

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
