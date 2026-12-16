"""Small independent boundary cases. Full real-data mutations run via accept.py."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from accept import load
from candidate import check
from journal import compare_wire, is_id
from platforms import catalog
from synthetic import exercise, self_test


class Boundaries(unittest.TestCase):
    def test_integer_keys(self):
        self.assertTrue(is_id(2**53-1))
        for key in (2**53, True, False, 0, -1, "101", None, 1.0):
            self.assertFalse(is_id(key))

    def test_archival_context_is_not_an_eighth_app(self):
        apps = exercise()["apps"]
        archive = dict(service_key="r6_history", app_id=8, capabilities=["read_only"])
        self.assertEqual(len(catalog(apps+[archive])), 7)
        with self.assertRaisesRegex(ValueError, "writeable R6 archive"):
            catalog(apps+[dict(archive, capabilities=["publish"])])

    def test_second_world_uses_nonfixture_keys(self):
        for shift in (0, 17777):
            report = self_test(shift)
            self.assertEqual(report["n"], 35)
            self.assertEqual(report["fixture"]["links"], 7)
            self.assertEqual(report["fixture"]["unique_known"], 5)
            self.assertEqual(report["fixture"]["spent_minutes"][1+shift], 60)

    def test_wrong_payload_after_receipt(self):
        data = exercise()
        step = next(x for x in data["steps"] if x["label"] == "comment")
        step["request"]["payload"]["text"] = "Другое сообщение"
        with self.assertRaisesRegex(ValueError, "payload"):
            check(data)

    def test_failed_action_cannot_cost(self):
        data = exercise()
        step = next(x for x in data["steps"] if x["label"] == "like_again")
        step["result"]["cost_minutes"] = 1
        with self.assertRaisesRegex(ValueError, "side effect on refusal"):
            check(data)

    def test_same_length_hole_is_not_complete(self):
        first = dict(seq=1, t=1, kind="born", subject=1)
        other = dict(first, seq=2, t=0, subject=2)
        page = dict(head_seq=2, events=[other, first])
        self.assertEqual(compare_wire([first, other], [page])["unique"], 2)
        with self.assertRaisesRegex(ValueError, "partial history"):
            compare_wire([first, other], [dict(page, events=[first, first])])

    def test_ambiguous_json_does_not_replace_a_counter(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"reads.json"
            for malformed in ('{"x":{"likes":2,"likes":1}}', '{"cost":NaN}'):
                path.write_text(malformed)
                with self.assertRaises(ValueError):
                    load(path)

    def test_example_not_admitted_as_capture(self):
        with tempfile.TemporaryDirectory() as folder:
            example, out = Path(folder)/"fixture.json", Path(folder)/"result"
            example.write_text(json.dumps(exercise()))
            proc = subprocess.run([sys.executable, "-B", Path(__file__).with_name("accept.py"),
                                   "--out", out, "--self-test", "--trace", example], capture_output=True)
            self.assertEqual(proc.returncode, 3)
            self.assertIn("not a candidate observation", load(out/"report.json")["error"])


if __name__ == "__main__":
    unittest.main()
