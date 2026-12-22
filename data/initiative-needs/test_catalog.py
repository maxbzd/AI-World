"""Offline regression tests through the catalog CLI, using disposable copies."""
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

CATALOG = Path(__file__).resolve().parent
CHECK = CATALOG.parents[1] / "scripts/check_initiative_needs.py"


class CatalogTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.rows = [json.loads(line) for line in
                     (CATALOG / "needs.jsonl").read_text("utf-8").splitlines()]
        self.sources = json.loads((CATALOG / "sources.json").read_text("utf-8"))
        self.schema = json.loads((CATALOG / "schema.json").read_text("utf-8"))
        self.need = self.rows[0]
        self.source = next(s for s in self.sources if s["id"] == self.need["source_id"])

    def check(self, *args, separator="\n"):
        lines = [json.dumps(row, ensure_ascii=False) for row in self.rows]
        (self.folder / "needs.jsonl").write_text(separator.join(lines) + "\n", "utf-8")
        for filename, content in (("sources.json", self.sources), ("schema.json", self.schema)):
            (self.folder / filename).write_text(json.dumps(content), "utf-8")
        return subprocess.run(
            [sys.executable, "-I", "-S", "-X", "utf8", str(CHECK), str(self.folder), *args],
            cwd=self.folder, capture_output=True, encoding="utf-8",
        )

    def rejected(self, diagnostic, *args, **kwargs):
        result = self.check(*args, **kwargs)
        self.assertEqual(result.returncode, 1, result)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn(diagnostic, result.stderr)

    def test_historical_summaries(self):
        for year, rows, sources in [(2015, 0, 0), (2016, 3, 1), (2017, 12, 3),
                                    (2018, 24, 5), (2019, 48, 15), (2020, 65, 19)]:
            with self.subTest(year=year):
                result = self.check("--year", str(year))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"OK: {rows} observations, {sources} sources", result.stdout)
                self.assertIn(f"Known by {year}: {rows}", result.stdout.splitlines())
                if year == 2019:
                    self.assertNotIn("2020", result.stdout)
                    self.assertIn("berlin=10, kyiv=13, london=5, new_york=7, warsaw=13",
                                  result.stdout)

    def test_invalid_cutoff(self):
        for year in ("0", "-1", "10000"):
            with self.subTest(year=year):
                self.assertEqual(self.check("--year", year).returncode, 2)

    def test_source_links(self):
        self.need["source_id"] = next(s["id"] for s in self.sources if s is not self.source)
        self.rejected("missing source or evidence")

    def test_orphan_evidence(self):
        self.rows.pop()
        self.rejected("unreferenced evidence")

    def test_source_scope(self):
        self.source["cities"] = ["berlin" if self.need["city"] != "berlin" else "kyiv"]
        self.rejected("does not cover")

    def test_missing_fields(self):
        self.need.pop("audience")
        self.rejected("missing or unexpected fields")
        self.schema["$defs"]["need"]["required"].remove("audience")
        self.rejected("schema.json")

    def test_empty_fields(self):
        for obj, field in [(self.need["game"], "visible_when"), (self.need, "audience"),
                           (self.source["evidence"][self.need["id"]], "locator")]:
            with self.subTest(field=field):
                value = obj[field]
                obj[field] = " "
                self.rejected("non-empty")
                obj[field] = value

    def test_engine_contract(self):
        self.need["problem"] = "ж" * 181
        self.rejected("180 characters")
        self.need["city"] = "kiev"
        self.rejected("invalid city")

    def test_skills(self):
        for skills, error in [(["teleport"], "unknown key"), ([], "non-empty list"),
                              (["care", "care"], "repeated key"),
                              (["care", "coding", "data", "reading"], "three skills")]:
            with self.subTest(skills=skills):
                self.need["game"]["skills"] = skills
                self.rejected(error)

    def test_publication(self):
        for published, error in [("2018-02-30", "invalid publication date"),
                                 ("9999-01", "date out of range")]:
            with self.subTest(published=published):
                self.source["published"] = published
                self.rejected(error)

    def test_invalid_urls(self):
        for suffix in ("user@host.org", "host.org:abc", "host.org:65536", ".",
                       "host..org", "host.org/%xx", "host.org\\abc"):
            with self.subTest(url=suffix):
                self.source["url"] = "https://" + suffix
                self.rejected("invalid HTTPS URL")

    def test_no_lookahead(self):
        late = next(row for row in self.rows if row["available_year"] == 2020)
        late["available_year"] = 2019
        self.rejected("available_year", "--year", "2019")
        late["available_year"] = 2020
        late["signal"] += " В 2024 году."
        # Filtering the summary must never bypass validation of a later observation.
        self.rejected("2024", "--year", "2019")

    def test_dated_evidence(self):
        self.source["evidence"][self.need["id"]]["fact"] += " В 2025 году."
        self.rejected("2025")

    def test_cross_year_period(self):
        year = int(self.source["published"][:4])
        self.need["signal"] += f" Сезон {year}/{(year + 1) % 100:02d}."
        self.rejected(str(year + 1))

    def test_london_sample_unit(self):
        # The denominators count schoolchildren, not distinct home addresses.
        signal = next(r["signal"] for r in self.rows if r["id"] == "london.air-address")
        self.assertIn("школьник", signal)
        self.assertCountEqual(re.findall(r"(\d+) из (\d+)", signal),
                              [("444", "450"), ("150", "441")])

    def test_near_duplicates(self):
        problem = self.need["problem"]
        for text in (problem.upper() + "!", " ".join(reversed(problem.split())),
                     problem + " Да.", " ".join(problem)):
            with self.subTest(text=text):
                self.rows[1]["problem"] = text
                self.rejected("near-duplicate problem")

    def test_duplicate_signal(self):
        self.rows[1]["signal"] = self.need["signal"]
        self.rejected("near-duplicate signal")

    def test_physical_json_lines(self):
        for bad in ("\v", "\f", "\u2028", "\n\n"):
            with self.subTest(separator=bad):
                self.rejected("needs.jsonl:", separator=bad)


if __name__ == "__main__":
    unittest.main()
