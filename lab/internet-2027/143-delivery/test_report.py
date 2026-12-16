"""Corrupt individual output copies. Never edit a game or its original export."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import shutil
import unittest

import report


class Audit(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="audit143-")
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        for name in ("baseline", "series", "joint", "fresh", "joint-fresh"):
            shutil.copy(Path(__file__).with_name(name + ".jsonl"), self.path)
        self.check()

    def check(self):
        with redirect_stdout(StringIO()):
            report.report(self.path)

    def corrupt(self, name, mutate):
        file = self.path / (name + ".jsonl")
        raw = file.read_bytes()
        rows = report.read(self.path, file.name)
        mutate(rows)
        file.write_text("".join(json.dumps(r) + "\n" for r in rows))
        try:
            with self.assertRaises((AssertionError, RuntimeError)):
                self.check()
        finally:
            file.write_bytes(raw)

    def test_baseline_and_seed_coverage(self):
        self.corrupt("baseline", lambda x: x[0].update(sha256=""))
        self.corrupt("series", lambda x: x[0]["off"].update(delivery=1))
        self.corrupt("fresh", lambda x: x[-1].update(legacy_reopen=False))
        self.corrupt("joint-fresh", lambda x: x.append(x[-1]))
        self.corrupt("joint-fresh", lambda x: x.__delitem__(slice(-5, None)))
        self.corrupt("joint", lambda x: x.clear())

    def test_physical_and_financial_evidence(self):
        def row(rows, name):
            return next(r for r in rows if r["mode"] == name)

        def penny(rows):
            # Net cash still balances; the seller has withheld one unit.
            r = row(rows, "cancel")
            r["after"][0] -= 1
            r["after"][1] += 1

        self.corrupt("joint", penny)
        self.corrupt("joint", lambda x: row(x, "cancel").update(available=0))
        self.corrupt("joint", lambda x: row(x, "door").update(received=2))
        self.corrupt("joint-fresh", lambda x: row(x, "pickup").update(world_id="wrong"))
        self.corrupt("joint-fresh", lambda x: row(x, "address").update(late=False))
        self.corrupt("joint-fresh", lambda x: row(x, "refuse")["trace"][6].__setitem__(1, 531))


if __name__ == "__main__":
    unittest.main()
