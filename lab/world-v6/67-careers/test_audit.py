"""Negative controls for the independent reader, not new simulation runs."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from audit import audit


class AuditControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = Path(__file__).with_name("check.jsonl").read_text().splitlines()
        cls.source = next(row for row in map(json.loads, rows)
                          if row["stages"].get("pay") and row["stages"].get("refund"))
        audit(cls.source)

    def setUp(self):
        self.row = deepcopy(self.source)
        events = self.row["trace"]
        self.pay = next(e for e in events if e["action"] == "pay")
        self.order = {e["action"]: e for e in events if e["order"] == self.pay["order"]}

    def rejected(self):
        with self.assertRaises(AssertionError):
            audit(self.row)

    def test_payment_by_worker(self):
        self.pay["actor"] = self.pay["worker"]
        self.rejected()

    def test_second_charge(self):
        self.pay["delta"][0] = -self.pay["delta"][1]
        self.rejected()

    def test_unmet_quality(self):
        event = self.order["deliver"]
        event["note"] = "Качество 0/100, нужно " + event["note"].split("нужно ")[1]
        self.rejected()

    def test_wrong_field(self):
        self.order["agree"]["field"] = "other"
        self.rejected()

    def test_future_sample(self):
        offer = self.order["offer"]
        offer["portfolio"]["at"] = offer["at"]
        self.rejected()

    def test_short_refund(self):
        refund = next(e for e in self.row["trace"] if e["action"] == "refund")
        refund["delta"][0] -= 1
        self.rejected()

    def test_short_reserve(self):
        self.row["escrow"][3] -= 1
        self.rejected()

    def test_overwork(self):
        self.row["creative_steps"][1] = 1
        self.rejected()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without python -O")
    unittest.main()
