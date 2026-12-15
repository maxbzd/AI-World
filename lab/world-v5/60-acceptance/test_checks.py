"""Fast checks of the observer, not a substitute for the actual game run."""
import json
import io
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace
import run

from desktop import cents, hash_of
from editor import changes_for, verified_write
from evidence import (FAIL, PASS, ABSENT, SKIP, Record, activity, compare, exact_edit,
                      exit_code, news_sources, payroll, retry_safe, unique_payments)
from trials import first_sequence

OP = {"op": "set_job", "profession": "Акустик", "wage_uah": 12345.67}
PREFIX = [(1, 0, "world_created", None, "{}")]
BEFORE = dict(hero=1, job="Акустик", wage=1111111, cash=90, events=1, log=hash_of(PREFIX),
              partner=2, family="old", others="untouched", since="2019-01-01",
              occupation=dict(field="service", schedule="part_time"), firms=[5])


def entry(target=1, op=OP):
    return 2, 0, "god", None, json.dumps(dict(type="god", targets=[target], ops=[op]))


def comparison():
    """Same receipt / state / history mutations for all three strategies."""
    body = {"targets": [1], "ops": [OP]}
    receipt = {"ok": True, "touched": 1}
    correct = PREFIX + [entry()]
    expected = dict(BEFORE, wage=1234567, events=2, log=hash_of(correct))
    cases = {
        "ok": ({}, correct), "cent": ({"wage": 1234568}, correct),
        "shift": ({"occupation": None}, correct), "employer": ({"firms": []}, correct),
        "relative": ({"partner": None}, correct), "cash": ({"cash": 89}, correct),
        "neighbour": ({"others": "changed"}, correct), "seniority": ({"since": None}, correct),
        "target": ({}, PREFIX + [entry(2)]),
        "wrong_command": ({}, PREFIX + [entry(op=dict(OP, wage_uah=12345.66))]),
        "duplicate": ({"events": 3}, correct + [entry()]),
        "prefix": ({}, [(1, 9, "different", None, "{}"), entry()]),
    }
    results = {}
    for key, (patch, rows) in cases.items():
        final = dict(expected, **patch)
        final["log"] = hash_of(rows)
        cheap = receipt["ok"] and final["wage"] == 1234567
        partial = cheap and all(BEFORE[k] == final[k] for k in ("job", "firms", "occupation", "cash"))
        try:
            verified_write(Mock(events=Mock(return_value=rows)), "copy", BEFORE, body, receipt)
            full = exact_edit(BEFORE, final, 1234567)
        except AssertionError:
            full = False
        results[key] = [cheap, partial, full]
    return results


class Observer(unittest.TestCase):
    def test_alternatives(self):
        results = comparison()
        self.assertEqual(results.pop("ok"), [True, True, True])
        self.assertEqual([sum(not ok for ok in mode) for mode in zip(*results.values())], [1, 4, 11])
        self.assertEqual([name for name, modes in results.items() if modes[-1]], [])

    def test_revision_bound_backup(self):
        draft = {"targets": [1], "apply": True, "revision": "A", "backup_id": "prior",
                 "changes": changes_for(BEFORE, BEFORE["job"], 1234567)}
        self.assertEqual(draft["changes"], {"wage": 12345.67})
        op = {"op": "edit", "changes": draft["changes"]}
        reply = {"ok": True, "targets": [1], "backup": "prior"}
        app = Mock()
        app.events.side_effect = {"copy": PREFIX + [entry(op=op)], "prior": PREFIX}.__getitem__
        self.assertEqual(verified_write(app, "copy", BEFORE, draft, reply), op)
        for change in ({"targets": [2]}, {"backup": "copy"}, {"ok": False}):
            with self.assertRaises(AssertionError):
                verified_write(app, "copy", BEFORE, draft, dict(reply, **change))
        app.events.side_effect = {"copy": PREFIX + [entry(op=op)], "prior": []}.__getitem__
        with self.assertRaises(AssertionError):
            verified_write(app, "copy", BEFORE, draft, reply)

    def test_replay_need_not_append_an_event(self):
        for code in (200, 409):
            self.assertTrue(retry_safe(OP, OP, code, BEFORE, BEFORE))
            self.assertFalse(retry_safe(OP, OP, code, BEFORE, dict(BEFORE, events=2)))
            self.assertFalse(retry_safe(OP, OP, code, BEFORE, dict(BEFORE, cash=91)))
            self.assertFalse(retry_safe(OP, {}, code, BEFORE, BEFORE))
        self.assertFalse(retry_safe(OP, OP, 500, BEFORE, BEFORE))

    def test_single_change(self):
        self.assertEqual(changes_for(BEFORE, "Инженер", 1111111), {"profession": "Инженер"})
        self.assertEqual(changes_for(BEFORE, BEFORE["job"], 0), {"wage": 0})
        with self.assertRaises(AssertionError):
            changes_for(BEFORE, "Инженер", 1)

    def test_exact_amount(self):
        self.assertEqual(cents(0), 0)
        self.assertEqual(cents("12345.67"), 1234567)
        for v in (1.999, "NaN", "Infinity"):
            with self.assertRaises(AssertionError):
                cents(v)

    def test_earnings_by_payer(self):
        rows = [(4, 77, "payday", 1, '{"id":1,"amount_minor":200}'),
                (5, 78, "business_monthly", None, '{"id":7,"wages":[[1,50],[8,60]]}')]
        observed = payroll(rows, 1)
        self.assertEqual(observed, [[4, 77, "outside", 200], [5, 78, 7, 50]])
        self.assertTrue(unique_payments(observed))
        self.assertFalse(unique_payments(observed + [[6, 78, 7, 50]]))
        with self.assertRaises(AssertionError):
            payroll([(6, 1, "payday", 1, '{"id":2,"amount_minor":3}')], 1)

    def test_prefix_length_and_changed_action(self):
        self.assertEqual(first_sequence(PREFIX, PREFIX*2), 2)
        self.assertEqual(first_sequence([entry()], [entry(3)]), 1)
        self.assertIsNone(first_sequence(PREFIX, PREFIX))
        a = dict(primitive={"kind": "visit"}, minutes=30, ok=True)
        rows = [(2, 0, "reflected", 1, "{}"),
                (3, 4, "action_resolved", 1, json.dumps({"actions": [a]}))]
        self.assertEqual(activity(rows, 1), [[4, "visit", True, 30]])
        self.assertIsNone(compare(activity(rows, 1), activity(rows[1:], 1)))
        self.assertEqual(compare([1], [1, 2])["index"], 1)

    def test_news_dates(self):
        item = dict(id="1-0", date="2019-01-01", kind="work")
        quote = dict(item, id=str((2**63-1)//2+1) + "-0", kind="market")
        self.assertEqual(news_sources([item, quote], PREFIX), ([1], [quote["id"]]))
        for bad in ([], [item, item], [dict(item, date="2019-01-02")], [dict(item, id="2-0")]):
            with self.assertRaises(AssertionError):
                news_sources(bad, PREFIX)

    def test_failed_screenshot_keeps_original_failure(self):
        page = Mock()
        page.is_closed.return_value = False
        page.screenshot.side_effect = RuntimeError("renderer gone")
        with TemporaryDirectory() as tmp:
            record = Record(Path(tmp))
            with redirect_stdout(io.StringIO()):
                record.verdict("original", False)
            run.failure_shot(page, record, "failure.jpg")
            self.assertEqual(record.results["steps"][0]["status"], FAIL)
            self.assertIn("renderer gone", record.results["capture_errors"][0]["error"])

    def test_windows_guard(self):
        args = SimpleNamespace(windows_package=["digest", "digest"])
        with TemporaryDirectory() as tmp, patch("run.subprocess.run") as install:
            rec = Record(Path(tmp))
            with patch("run.os.name", "posix"):
                run.package(args, rec)
            self.assertEqual(rec.results["steps"][-1]["status"], SKIP)
            with patch("run.os.name", "nt"), patch.dict("os.environ", {}, clear=True):
                with self.assertRaises(AssertionError), redirect_stdout(io.StringIO()):
                    run.package(args, rec)
            self.assertEqual(rec.results["steps"][-1]["status"], FAIL)
            install.assert_not_called()

    def test_red_is_sticky(self):
        with TemporaryDirectory() as tmp:
            record = Record(Path(tmp))
            with redirect_stdout(io.StringIO()):
                record.verdict("first", False)
                record.verdict("second", True)
            self.assertEqual([x["status"] for x in record.results["steps"]], [FAIL, PASS])
        self.assertEqual(exit_code({PASS: 20, FAIL: 1, SKIP: 2}), 1)
        for status in (ABSENT, SKIP):
            self.assertEqual(exit_code({PASS: 20, status: 1}), 2)
        self.assertEqual(exit_code({}), 2)
        self.assertEqual(exit_code({PASS: 1}), 0)


if __name__ == "__main__":
    unittest.main()
