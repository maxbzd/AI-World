"""Targeted drift checks against the checkout, not a Rust test or a game launch."""
import re
import unittest
from pathlib import Path

from culture import FORM, SUBJECTS
from journal import TABLE, fixture

CORE = Path(__file__).resolve().parents[3] / "core" / "src"


def source(stem):
    return (CORE / f"{stem}.rs").read_text(encoding="utf-8")


class ProjectFormat(unittest.TestCase):
    def test_training_menu(self):
        life = source("life")
        activities = {key: (int(minutes), int(fee)) for key, minutes, fee in re.findall(
            r'\("(\w+)", "[^"]+", (\d+), (\d+)\)', life)}
        self.assertEqual({k: activities[k] for k in FORM}, FORM)
        subjects = life.split("pub const SUBJECTS:")[1].split("];")[0]
        for topic in SUBJECTS:
            self.assertIn(f'("{topic}",', subjects)

    def test_store_table_and_event_tags(self):
        store = source("store")
        events = source("events")
        self.assertIn(" ".join(TABLE.split()), " ".join(store.split()))
        self.assertIn("serde_json::to_string(ev)", store)
        for _, payload in fixture():
            self.assertIn(f'=> "{payload["type"]}"', events)
        self.assertIn('tag = "type", rename_all = "snake_case"', events)

    def test_choice_and_entry_fields(self):
        action = list(fixture())[-1][1]["actions"][0]
        entry = action["effects"][0][1]["record"]["entry"]
        for name, fields in (("Choice", set(action["primitive"]) - {"kind"}), ("Entry", set(entry))):
            body = source("life").split(f"pub struct {name} {{")[1].split("}")[0]
            self.assertEqual(set(re.findall(r"pub (\w+):", body)), fields)
        self.assertIn("Leisure { #[serde(flatten)] choice: crate::life::Choice }", source("model"))
        self.assertIn('tag = "change", rename_all = "snake_case"', source("life"))

    def test_news_rule_and_attendance(self):
        self.assertIn("*likes >= 100 || *new_followers >= 50", source("news"))
        self.assertIn("attended: met", source("life"))
        self.assertIn("failed: !met", source("life"))
        self.assertIn("Event::GroupMonthly { group: gid, pairs }", source("sim"))
