"""No real saves. Run after build.py <scratch> a b."""
from contextlib import closing, redirect_stdout
from copy import deepcopy
import io
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from build import replace
import measure as m


class Harness(unittest.TestCase):

    def test_standalone_location(self):
        from desktop import repo_resources
        # Exercise the logic on a shallow path, without needing Windows or root access.
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            exe = root / "bin/AIWorld.exe"
            (root / "providers.toml").touch()
            script = root / "lab/world-v5/53-scale/desktop.py"
            self.assertIsNone(repo_resources(Path(root.anchor) / "Games/desktop.py", exe))
            self.assertIsNone(repo_resources(root / "other/folder/53-scale/desktop.py", exe))
            self.assertEqual(repo_resources(script, exe), root)
            exe.parent.mkdir()
            (exe.parent / "providers.toml").touch()
            self.assertIsNone(repo_resources(script, exe))

    def test_loader_record(self):
        import json
        from check_results import DATA, envelope
        fixture = json.loads((DATA / "envelope.json").read_text())
        envelope(fixture)
        for change in (dict(checks=fixture["checks"][:1]), dict(starter_limit=3000),
                       dict(journal=""), dict(ram_mib=5), dict(step_us=0)):
            with self.assertRaises(RuntimeError):
                envelope({**fixture, **change})

    def test_hooks_fail_closed(self):
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "source"
            file.write_text("repeat repeat")
            for hook in ("absent", "repeat"):
                with self.assertRaises(ValueError):
                    replace(file, hook, "no")
            self.assertEqual(file.read_text(), "repeat repeat")

    def test_engine_filters_are_real(self):
        from build import engine_cases, ROOT
        cases = engine_cases(ROOT)
        self.assertEqual(len(cases), 14)
        self.assertIn("asking_ahead_in_parallel_does_not_change_the_world", cases)
        with self.assertRaises(ValueError):
            engine_cases(ROOT, ["looking_ahead"])

    def test_stream_record_must_match(self):
        from check_results import stream_pair
        ref = dict(exe="stock", n=500, seed=1, steps=[7], event_sha256="hash",
                   events=505, digest="world", http_us=[1500000], pages=[2])
        other = {**ref, "exe": "wake", "http_us": [400000]}
        stream_pair(ref, other, 500, 7, 1, "wake")
        for change in (dict(event_sha256="different"), dict(events=506), dict(pages=[1]),
                       dict(http_us=[]), dict(steps=[8]), dict(digest="other")):
            with self.assertRaises(RuntimeError):
                stream_pair(ref, {**other, **change}, 500, 7, 1, "wake")

    def test_last_complete_checkpoint(self):
        rows, valid = m.snapshot(['{"day":1}\n', '{"day":2}\n', '{"da'])
        self.assertFalse(valid)
        self.assertEqual(rows[-1]["day"], 2)
        self.assertEqual(m.snapshot([]), ([], True))

    def test_partial_evidence_not_accepted(self):
        from report import read
        sample = Path(__file__).parent / "results/pilot.jsonl"
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "partial.jsonl"
            lines = sample.read_text().splitlines()
            for drop in (1, 2, 3):
                file.write_text("\n".join(lines[:-drop]))
                with self.assertRaises(RuntimeError):
                    read([file])

    def test_real_disk_stop_preserves_progress(self):
        import json
        import resource
        original = m.limits

        def short_budget():
            original()
            # Constrain only this throw-away child, never fill the host disk.
            _, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
            resource.setrlimit(resource.RLIMIT_FSIZE, (budget * m.MIB, hard))

        with TemporaryDirectory(dir=BINS) as tmp, patch.object(m, "limits", short_budget):
            # Even a cast alone needs a WAL. No checkpoint is better than
            # inventing progress when the initial transaction cannot finish.
            budget = 3
            output = io.StringIO()
            with redirect_stdout(output), self.assertRaisesRegex(RuntimeError, "engine exited"):
                m.launch(BINS / "b", Path(tmp) / "before.db", 150, 53533)
            early = json.loads(output.getvalue())
            self.assertIsNone(early["checkpoint"])
            self.assertNotIn("last_complete", early)
            print(output.getvalue(), end="")

            budget = 9
            output = io.StringIO()
            with redirect_stdout(output), self.assertRaisesRegex(RuntimeError, "engine exited"):
                m.launch(BINS / "b", Path(tmp) / "limited.db", 500, 53533)
            record = json.loads(output.getvalue())
            self.assertNotEqual(record["status"], 0)
            day = record["checkpoint"]
            self.assertTrue(1 <= day < 31)
            point = record["last_complete"]
            self.assertEqual(point["day"], day)
            self.assertTrue(all(point[k] > 0 for k in ("us", "db_bytes", "peak_kib")))
            print(output.getvalue(), end="")

    def test_missing_pilot(self):
        for sizes in ([3000], [3000, 1000], [1000, 1000, 3000]):
            with self.assertRaises(RuntimeError):
                m.matrix(None, sizes, [53], ["a"])

    def test_guard_uses_worst_variant(self):
        small = dict(n=1000, live_kib=50 << 10, open_kib=30 << 10, peak_bytes=10 << 20)
        with patch.object(m, "available", return_value=2048), redirect_stdout(io.StringIO()):
            m.guard([small])
            for change in (dict(n=500), dict(peak_bytes=64 << 20), dict(open_kib=202 << 10)):
                with self.assertRaises(RuntimeError):
                    m.guard([small, {**small, **change}])
        with patch.object(m, "available", return_value=256), self.assertRaises(RuntimeError):
            m.guard([small])

    def test_budget_before_launch(self):
        with patch.object(m, "available", return_value=1), patch.object(m, "launch") as launch:
            with self.assertRaises(RuntimeError):
                m.trial(Path("a"), Path("."), 3000, 53)
            launch.assert_not_called()

    def test_all_invariants_checked(self):
        ref = dict(n=5, seed=53, states=[dict(world="h", money="m", obligations="o", now=1)],
                   proof=dict(events="e", decisions="d", counts={"x": 1}, actions={"x": 1}))
        m.compatible(ref, deepcopy(ref))
        for key in ref["proof"]:
            altered = deepcopy(ref)
            altered["proof"][key] = None
            with self.assertRaises(RuntimeError):
                m.compatible(ref, altered)
        for key in ref["states"][0]:
            altered = deepcopy(ref)
            altered["states"][0][key] = None
            with self.assertRaises(RuntimeError):
                m.compatible(ref, altered)

    def test_reopened_writer_and_reader_interoperate(self):
        # A's player save must continue on B, and vice versa.
        with TemporaryDirectory(dir=BINS) as parent:
            db = Path(parent) / "continuous.db"
            initial = m.launch(BINS / "a", db, 150, 53531)[-1]["state"]
            history = m.audit(db)
            for writer, reader in [("a", "b"), ("b", "a")]:
                split = Path(parent) / f"{writer}.db"
                week = m.launch(BINS / writer, split, 150, 53531, 7)
                rest = m.launch(BINS / reader, split, 150, 53531, 24, True)
                self.assertEqual(week[-1]["state"], rest[0]["state"])
                self.assertEqual(initial, rest[-1]["state"])
                self.assertEqual(history, m.audit(split))

    def test_mutations(self):
        with TemporaryDirectory(dir=BINS) as parent:
            db = Path(parent) / "corrupt.db"
            m.launch(BINS / "b", db, 150, 53532, 1)
            hist = m.audit(db)
            with closing(sqlite3.connect(db)) as c:
                # Equivalent JSON and action counts, different journal bytes.
                with c:
                    c.execute("""UPDATE events SET payload=payload || ' '
                                 WHERE seq=(SELECT min(seq) FROM events WHERE kind='action_resolved')""")
                changed = m.audit(db)
                self.assertNotEqual(hist["events"], changed["events"])
                self.assertNotEqual(hist["decisions"], changed["decisions"])
                self.assertEqual(hist["actions"], changed["actions"])
                with c:
                    c.execute("DELETE FROM events WHERE seq=3")
                with self.assertRaisesRegex(RuntimeError, "non-contiguous"):
                    m.audit(db)
            with self.assertRaisesRegex(RuntimeError, "engine exited"):
                m.launch(BINS / "b", db, 150, 53532, 0, True)


if __name__ == "__main__":
    BINS = Path(sys.argv.pop(1)).resolve(strict=True)
    unittest.main(verbosity=2)
