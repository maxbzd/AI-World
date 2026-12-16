import copy
import json
import subprocess
import unittest

import study


class Check(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        binary = study.build()
        cls.text = "Речной путеводитель: общий черновик; анонс; гонорар"
        cls.req = {"joint", "post", "fee"}
        cls.row = json.loads(subprocess.check_output(
            [binary, cls.text, "--seed", "55101", "--kopecks", "1500"]))[2][3]
        study.validate(cls.text, cls.req, cls.row, study.BUDGETS["main"])

    def setUp(self):
        self.r = copy.deepcopy(self.row)

    def reject(self, budget=study.BUDGETS["main"]):
        with self.assertRaises(AssertionError):
            study.validate(self.text, self.req, self.r, budget)

    def test_no_terminal_without_matching_native_event(self):
        self.r["ledger"]["slots"] = 4
        self.reject()
        self.r["terminal"] = (100, 44640, {"type": "died", "id": 3})
        self.reject()

    def test_not_a_full_fee(self):
        seq = self.r["ledger"]["proof"]["fee"]
        ev = next(e for n, _, e in self.r["receipts"] if n == seq)
        ev["actions"][0]["effects"][1][1]["amount"] = 900
        self.reject()

    def test_unknown_approval(self):
        self.r["trace"][0]["choice"] = None
        self.reject()

    def test_understated_cost(self):
        self.r["minutes"] -= 1
        self.reject()

    def test_double_receipt(self):
        self.r["receipts"].append(self.r["receipts"][-1])
        self.reject()

    def test_false_budget(self):
        self.reject((1499, 480, 5))

    def test_reservation_must_fit(self):
        self.r["trace"][0]["reserve"] = 480
        self.reject()

    def test_missing_coauthor(self):
        self.r["peer_commands"] = 0
        self.reject()

    def test_second_person_not_guaranteed(self):
        self.r["ledger"]["proof"]["joint"] = 0
        self.reject()

    def test_per_command_price_guard(self):
        next(t for t in self.r["trace"] if t["choice"]
             and t["choice"]["kind"] == "transfer")["allow_cash"] = 1499
        self.reject()


if __name__ == "__main__":
    unittest.main()
