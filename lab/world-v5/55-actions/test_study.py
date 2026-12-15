"""Positive controls for the independent adjudicator. No control data used."""
import copy
import json
import subprocess
import unittest

import study


class EvidenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text, tags = study.DEV[2]
        cls.req = set(tags.split(","))
        cfg, _, rows = json.loads(subprocess.check_output(
            [study.cargo(), cls.text, "--seed", "55103", "--spend"], cwd=study.ROOT))
        cls.real = rows[2]
        if cfg["seed"] != 55103 or cls.real["completion"] != "full":
            raise RuntimeError("The control example changed")
        study.inspect(cls.text, cls.req, cls.real)

    def setUp(self):
        self.row = copy.deepcopy(self.real)

    def rejects(self):
        with self.assertRaises(AssertionError):
            study.inspect(self.text, self.req, self.row)

    def event(self, tag):
        seq = self.row["ledger"]["proof"][tag]
        return next(ev for n, _, ev in self.row["receipts"] if n == seq)

    def test_wrong_author(self):
        act = self.event("fee")["actions"][0]
        act["effects"][1][0] = 2
        self.rejects()

    def test_unsolicited_contribution(self):
        for _, _, ev in self.row["receipts"]:
            for act in ev.get("actions", []):
                if act["primitive"]["kind"] == "project_reply":
                    act["primitive"]["accept"] = False
        self.rejects()

    def test_calendar_is_not_attendance(self):
        for i, delta in self.event("meet")["effects"]:
            if i == 3 and delta.get("record", {}).get("change") == "calendar":
                delta["record"].update(attended=False, failed=True)
        self.rejects()

    def test_one_cent_off(self):
        self.row["ledger"]["paid"] += 1
        self.rejects()

    def test_other_practice(self):
        receipt = self.event("editing")["actions"][0]
        for _, delta in receipt["effects"]:
            if delta.get("record", {}).get("change") == "session":
                delta["record"]["entry"]["subject"] = "drawing"
        self.rejects()

    def test_missing_post(self):
        self.event("post")["actions"][0]["effects"].clear()
        self.rejects()

    def test_wrong_status(self):
        self.row["completion"] = "partial"
        self.rejects()

    def test_extra_goal_not_just_a_new_name(self):
        with self.assertRaises(AssertionError):
            study.inspect(self.text, self.req | {"camera"}, self.row)
