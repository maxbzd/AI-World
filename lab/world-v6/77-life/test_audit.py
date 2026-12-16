"""Deliberate counterexamples: synthetic records, never part of the measured series."""
import unittest

from audit import Audit, DAY, minutes


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.a = Audit()

    def step(self, stage, at, speaker=None, reward=None, work=None, minutes_paid=75):
        job = dict(day=0, owner=1, helper=2, mode="flex")
        mark = dict(kind="help", stage=stage, reason="none", job=job)
        actor = speaker or (2 if stage in ("yes", "no", "start") else 1)
        fx = [[actor, {"type": "life", "record": {"change": "after_work", "receipt": mark}}]]
        fx.extend([[i, {"type": "remember"}] for i in (1, 2)])
        if (reward if reward is not None else stage == "thanks"):
            fx.append([1, {"type": "relation", "with": 2, "d": .02}])
        working = stage == "start" if work is None else work
        if working:
            fx.extend([[actor, {"type": "stat", "stat": "energy", "d": -5}],
                       [actor, {"type": "life", "record": {"change": "session",
                        "entry": {"activity": "chores", "at": at, "minutes": minutes_paid}}}]])
            self.a.action(actor, at, at, {"primitive": {"kind": "leisure", "activity": "chores"},
                           "effects": fx, "ok": True, "minutes": minutes_paid, "note": ""})
        else:
            self.a.help(at, at, actor, mark, fx)

    def yes(self):
        self.step("ask", 1260)
        self.step("yes", 1270)

    def test_full_chain_across_days(self):
        self.yes()
        self.step("start", DAY+1280)
        self.step("done", DAY+1355)
        self.step("thanks", DAY+1365)
        m = self.a.finish()
        self.assertEqual((m["max_load"], m["chat"], m["helper"], m["later"]), (80, 15, 75, 1))
        self.assertEqual(m["unfulfilled"], 0)

    def test_reward_before_work(self):
        self.step("ask", 1260)
        with self.assertRaisesRegex(ValueError, "premature"):
            self.step("yes", 1270, reward=True)

    def test_self_consent(self):
        self.step("ask", 1260)
        with self.assertRaisesRegex(ValueError, "speaker"):
            self.step("yes", 1270, speaker=1)

    def test_repeat(self):
        self.yes()
        with self.assertRaisesRegex(ValueError, "repeated"):
            self.step("ask", 1260)

    def test_fake_work(self):
        self.yes()
        with self.assertRaisesRegex(ValueError, "invisible"):
            self.step("start", 1280, work=False)

    def test_chore_shortened(self):
        self.yes()
        with self.assertRaisesRegex(ValueError, "wrong cost"):
            self.step("start", 1280, minutes_paid=1)

    def test_unearned_completion(self):
        self.yes()
        self.step("start", 1280)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            self.step("done", 1354)

    def test_late(self):
        self.yes()
        with self.assertRaisesRegex(ValueError, "late"):
            self.step("start", 3*DAY+1280)

    def test_edge_and_collision(self):
        self.a.reserve(1, 1080, 90, 10, "meeting")
        self.a.reserve(1, 1170, 75, 11, "chores", True)
        self.a.finish()
        self.a.reserve(1, 1244, 1, 12, "message")
        with self.assertRaisesRegex(ValueError, "overbooked"):
            self.a.finish()

    def test_shift(self):
        self.assertEqual([minutes("shifts", d) for d in range(4)], [660, 660, 0, 0])
        self.a.jobs[1] = "shifts"
        self.a.reserve(1, 1199, 5, 1, "chat", True)
        with self.assertRaisesRegex(ValueError, "overbooked"):
            self.a.finish()
