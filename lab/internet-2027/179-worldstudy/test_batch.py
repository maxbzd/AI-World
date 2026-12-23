import json,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from campaign import remaining,run,validate_saved

class BatchTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.d=Path(temp.name)
        self.args=SimpleNamespace(out=self.d,game=Path(sys.executable),lock=self.d/"lock")
        self.real=Path(__file__).with_name("evidence")/"179001A.json"
    def test_reject_swapped_checkpoint(self):
        with self.assertRaises(ValueError):validate_saved(self.real,179001,7,"B")
    def test_checkpoint_not_just_present(self):
        (self.d/"179001A.json").write_text("{}")
        with self.assertRaises(ValueError):run(self.args)
    def test_stale_lease_requires_reconciliation(self):
        (self.d/"active-179001A-old.json").write_text("{}")
        with self.assertRaisesRegex(ValueError,"unfinished"):run(self.args)
    def test_budget_rejects_negative(self):
        (self.d/"time-test.txt").write_text("-1")
        with self.assertRaises(ValueError):remaining(self.d)
    def test_timeout_retries_charged_independently(self):
        with patch("campaign.execute",side_effect=RuntimeError("native refused")):
            for _ in range(2):
                with self.assertRaisesRegex(RuntimeError,"native refused"):run(self.args)
        self.assertEqual(len(list(self.d.glob("time-*.txt"))),2)
        self.assertFalse((self.d/"179001A.json").exists())
    def test_partial_invalid_output_never_published(self):
        def invalid(cmd,_):Path(cmd[-1]).write_text("truncated")
        with patch("campaign.execute",side_effect=invalid):
            with self.assertRaises(json.JSONDecodeError):run(self.args)
        self.assertFalse((self.d/"179001A.json").exists())
        self.assertEqual(len(list(self.d.glob("*.partial"))),1)
if __name__=="__main__":unittest.main()
