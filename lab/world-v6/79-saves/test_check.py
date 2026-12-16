"""Negative controls for the observer, not claims about Desktop."""
from contextlib import closing, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from check import (Build, Lab, cross_version, disk, exact_credit, make_gap,
                   neighbours, rejection, retry_safe)
from desktop import Desktop
from unittest.mock import patch
from types import SimpleNamespace

BASE = dict(cash=10000, events=38, wage=1111111, partner=2, family="f",
            job="field", occupation={"schedule": "part_time"}, ties="t",
            others="o", log="prefix", digest="old", roster="household")
ONCE = dict(BASE, cash=11337, events=39, log="once", digest="new")


class Observer(unittest.TestCase):
    def test_money_and_history(self):
        self.assertTrue(exact_credit(BASE, ONCE))
        for k, value in (("cash", 11336), ("events", 40), ("wage", 0),
                         ("partner", None), ("family", "x"), ("ties", "x"),
                         ("job", "changed"), ("occupation", None), ("others", "x")):
            with self.subTest(k=k):
                self.assertFalse(exact_credit(BASE, dict(ONCE, **{k: value})))

    def test_cross_version_is_not_just_a_digest(self):
        self.assertTrue(cross_version(BASE, dict(BASE, digest="new", others="extended")))
        for key in ("log", "events", "wage", "cash", "family", "occupation", "roster"):
            self.assertFalse(cross_version(BASE, dict(BASE, **{key: "bad"})))

    def test_generic_400_is_not_a_version_boundary(self):
        message = "corrupt event payload: unknown variant `edit`"
        self.assertEqual(rejection(message, "43"), "E79_UNSUPPORTED")
        self.assertEqual(rejection(message, "44"), "E79_REFUSED")
        self.assertEqual(rejection("different pack", "43"), "E79_REFUSED")

    def test_neighbours_include_work_money_and_relationships(self):
        worker = dict(id=2, name="B", alive=True, cash_uah=20, wage_uah=3,
                      employer=None, profession="x", occupation=None, relations=[])
        old = neighbours([worker])
        self.assertEqual(neighbours([dict(worker, new_display_field=True)]), old)
        for change in (dict(cash_uah=20.01), dict(employer=2), dict(relations=[1])):
            self.assertNotEqual(neighbours([dict(worker, **change)]), old)

    def test_retry(self):
        for status in (200, 409):
            self.assertTrue(retry_safe("same", "same", status, ONCE, ONCE))
            self.assertFalse(retry_safe("same", "same", status, ONCE, dict(ONCE, events=40)))
            self.assertFalse(retry_safe("same", "same", status, ONCE, dict(ONCE, cash=12674)))
            self.assertFalse(retry_safe("same", "other", status, ONCE, ONCE))
        self.assertFalse(retry_safe("x", "x", 500, ONCE, ONCE))

    def test_middle_gap_survives_sqlite_check_and_last_seq(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            copy = root / "worlds" / "copy"
            copy.mkdir(parents=True)
            with closing(sqlite3.connect(copy / "world.db")) as db:
                db.executescript("""
                    CREATE TABLE events(seq INTEGER PRIMARY KEY AUTOINCREMENT,t,kind,subject,payload);
                    INSERT INTO events(t) VALUES(0),(0),(0);
                    CREATE TABLE meta(key,value);
                    CREATE TABLE llm_calls(key);""")
            app = Desktop(root, 0)
            before = disk(app, "copy")
            self.assertEqual(make_gap(app, "copy"), {"removed": 2, "head": 3, "integrity": "ok"})
            after = disk(app, "copy")
            self.assertEqual(before["seq"], after["seq"])
            self.assertNotEqual(before["log"], after["log"])
            self.assertRaises(AssertionError, make_gap, app, "copy")

    def test_interrupted_run_is_never_green(self):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            root = Path(tmp)
            lab = Lab({"R6": None}, SimpleNamespace(out=root, seeds=[1]))
            lab.seed = 1
            with self.assertRaises(KeyboardInterrupt):
                with lab.case("matrix"):
                    with lab.case("nested"):
                        pass
                    raise KeyboardInterrupt()
            partial = json.loads((root / "result.json").read_text())
            self.assertFalse(partial["complete"])
            self.assertEqual(partial["counts"], {"IN_PROGRESS": 1, "OK": 1})
            self.assertNotIn("exit_code", partial)

    def test_bad_identity_stops_before_world(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            build = Build("R6", root, root, "a" * 40)
            lab = Lab({"R6": build}, SimpleNamespace(out=root, seeds=[42], chromium=None))
            with patch("check.launch") as launch, patch.object(lab, "world") as world, redirect_stdout(StringIO()):
                client = launch.return_value.__enter__.return_value
                client.call.return_value = dict(commit="b" * 40, version="0.3.2")
                self.assertEqual(lab.run(), 1)
                world.assert_not_called()
            self.assertEqual(lab.data["rows"][0]["code"], "E79_CHECK")


if __name__ == "__main__":
    unittest.main()
