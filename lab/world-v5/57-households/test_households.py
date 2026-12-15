"""Bench fixtures isolate edge conditions; Core tests require the release adapter."""
from copy import deepcopy
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from audit import check_meeting, check_path
from engine import DAY, END, ROOT, Log, World, receipt
from planner import Duty, Evening, Ledger, OFFSET, plan, room, spare
from screen import story
from trial import HERE, play, totals

EXE = Path(os.environ.get("HOUSEHOLDS57", HERE / "target/release/households57")).resolve()


def bench():
    people = {i: dict(available=True, alive=True, away=None, age=34, city="kyiv",
                      district="one", parents=[], children=[], study=False, work=[480] * 5,
                      pending=False, health=80, energy=77, agree=.8, mood=75, social=.6,
                      interest="music", fatigue=8, wake=None, weekly=1, booking=None, last=None,
                      unread=[], deadlines=[], bonds={str(j): .65 for j in range(1, 8) if j != i})
              for i in range(1, 9)}
    people[2].update(parents=[4], children=[8])
    people[8].update(age=9, available=False, parents=[2])
    return SimpleNamespace(seed=57000, at=OFFSET, log=Log(), people=people, play=Mock())


class Guards(unittest.TestCase):
    def setUp(self):
        self.w = bench()
        self.ledger = Ledger()
        self.e = Evening(self.w, self.ledger, "C")
        self.e.plans = dict.fromkeys(self.e.plans, "free")
        self.task = self.e.tasks[0]
        self.actor = next(i for i in self.e.plans if i not in self.e.taken)
        self.task.helper = self.actor
        self.task.address_book[self.actor] = ("kyiv", "one")

    def accepted(self):
        self.task.note("intent", OFFSET)
        self.task.note("asked", OFFSET, 10)
        self.task.note("accepted", OFFSET + 10, 11)
        self.w.at += 20

    def test_duplicate_assignment_even_with_different_owner(self):
        t = self.task
        for owner in [t.owner, self.actor]:
            with self.assertRaises(ValueError):
                self.ledger.add(Duty(0, owner, t.kind, t.for_id))

    def test_duplicate_completion_and_rolling_cap(self):
        self.accepted()
        self.ledger.settle(self.task, self.w.at, 12)
        with self.assertRaises(ValueError):
            self.ledger.settle(self.task, self.w.at, 13)
        self.assertFalse(self.ledger.allowed(0, self.actor))
        self.ledger.served[self.actor].append(3)
        self.assertFalse(self.ledger.allowed(6, self.actor))
        self.assertTrue(self.ledger.allowed(7, self.actor))

    def test_busy_cannot_serve(self):
        self.accepted()
        self.w.log.reserve(self.actor, self.w.at + 60, 12, 77)
        self.e.finish(self.task)
        self.assertEqual(self.task.status, "cancelled")
        self.w.play.assert_not_called()

    def test_previous_cooldown_and_pending_choice(self):
        p = self.w.people[1]
        p["last"] = OFFSET - DAY + 1
        self.assertFalse(room(self.w, 1, 75))
        p["last"] -= 1
        self.assertTrue(room(self.w, 1, 75))
        p["pending"] = True
        self.assertFalse(room(self.w, 1, 75))

    def test_booking_intersection_and_adjacent_slots(self):
        p = self.w.people[1]
        for gap, free in [(-90, True), (-89, False), (74, False), (75, True)]:
            p["booking"] = {"when": OFFSET + gap}
            self.assertEqual(room(self.w, 1, 75), free)

    def test_expired_and_moved_obligations(self):
        self.accepted()
        self.w.at += DAY
        self.assertEqual(self.task.still_needed(self.w), "expired")
        self.w.at -= DAY
        for p in self.w.people.values():
            p["district"] = "new"
        self.e.finish(self.task)
        self.e.thanks(self.task)
        self.assertEqual(self.task.status, "moved")
        self.w.play.assert_not_called()

    def test_no_need_after_native_completion(self):
        self.accepted()
        self.w.log.native_chores[0, self.task.owner] = 42
        self.e.finish(self.task)
        self.e.thanks(self.task)
        self.w.play.assert_not_called()
        self.assertEqual(self.task.status, "covered")

    def test_loss_of_kin_link_and_age(self):
        self.w.people[2]["parents"] = []
        self.assertEqual(Duty(0, 2, "care", 4).still_needed(self.w), "withdrawn")
        self.w.people[8]["age"] = 18
        self.assertEqual(Duty(0, 2, "school", 8).still_needed(self.w), "withdrawn")

    def test_shift_and_minor_reserve_cannot_be_pooled(self):
        self.w.people[2]["work"][0] = 660
        self.assertEqual(spare(self.w, 2), 15)
        self.assertFalse(room(self.w, 2, 75))
        self.assertTrue(room(self.w, 2, 5, session=False))
        self.assertFalse(room(self.w, 8, 5, session=False))
        self.assertGreater(spare(self.w, 4), 75)

    def test_deadline_and_return_wake(self):
        # Regression: seed 57003/D, a reply to #6 arrived at 24403 during practice.
        self.w.at = 24320
        self.w.people[1].update(wake=24353, unread=[6])
        self.assertFalse(room(self.w, 6, 90))
        self.w.people[1]["unread"] = []
        self.assertTrue(room(self.w, 6, 90))
        self.w.people[6]["deadlines"] = [24400]
        self.assertFalse(room(self.w, 6, 90))

    def test_cross_midnight_and_failed_native_time(self):
        self.w.log.add(1, DAY - 20, {"type": "action_resolved", "id": 1, "intent": "x",
                       "actions": [{"ok": False, "minutes": 30, "primitive": {"kind": "date"}}]})
        self.assertEqual(self.w.log.used(1, 1), 10)
        self.w.at = DAY - 10
        self.assertFalse(room(self.w, 3, 15))

    def test_voluntary_refusal_has_no_work_or_gratitude(self):
        self.task.note("asked", OFFSET, 10)
        self.w.at += 10
        self.w.play.return_value = 11, True
        with patch("planner.draw", return_value=.999):
            self.e.reply(self.task)
        self.e.finish(self.task)
        self.e.thanks(self.task)
        self.assertEqual(self.task.status, "declined")
        self.assertEqual(self.w.play.call_count, 1)

    def test_closed_channel_not_an_offer(self):
        self.e.plans[self.task.owner] = "practice"
        self.w.play.return_value = 20, False
        self.e.offer(self.task)
        self.e.reply(self.task)
        self.e.finish(self.task)
        self.assertEqual(self.task.status, "not_sent")
        self.assertEqual(self.w.play.call_count, 1)

    def test_failed_chores_are_not_done(self):
        self.accepted()
        self.w.play.return_value = 90, False
        with patch("planner.plan", return_value="free"):
            self.e.finish(self.task)
        self.e.thanks(self.task)
        self.assertEqual(self.task.status, "failed")
        self.assertEqual(self.w.play.call_count, 1)

    def test_gender_and_job_label_are_not_inputs(self):
        def snapshot():
            return (self.e.candidate(self.task),
                    [plan(self.w.seed, 0, i, p) for i, p in self.w.people.items()])
        reference = snapshot()
        self.assertIsNotNone(reference[0])
        for i, p in self.w.people.items():
            p["sex"] = i % 2
            p["job"] = ["role-" + str(100 - i)]
        self.assertEqual(snapshot(), reference)

    def test_hobbies_not_locked_to_weekly_duties(self):
        for i in range(1, 8):
            slots = {plan(seed, day, i, self.w.people[i]) for seed in range(57001, 57005)
                     for day in range(60) if (seed + day) % 7 == i - 1}
            self.assertIn("free", slots)
            self.assertIn("practice", slots)

    def test_cancel_before_invite_or_after_move(self):
        for changed in (False, True):
            self.e.consider_meeting()
            q = self.ledger.meetings[0]
            if changed:
                self.w.people[q["pair"][1]]["city"] = "elsewhere"
            else:
                self.e.cancel_meeting()
            self.e.invite()
            self.assertEqual(q["status"], "cancelled")
        self.w.play.assert_not_called()

    def test_guest_keeps_tonights_hobby_and_weekly_limit(self):
        self.e.shared_evenings = True
        self.e.plans[3] = "practice"
        self.e.plans[2] = "free"
        self.assertIn((2, 3), self.e.possible_meetings())
        self.assertNotIn((3, 2), self.e.possible_meetings())
        self.e.shared_evenings = False
        self.assertNotIn((2, 3), self.e.possible_meetings())
        self.e.shared_evenings = True
        self.ledger.meetings[-6] = dict(pair=(4, 3), status="sent")
        self.assertNotIn((2, 3), self.e.possible_meetings())
        self.ledger.meetings[-7] = self.ledger.meetings.pop(-6)
        self.assertIn((2, 3), self.e.possible_meetings())
        self.w.people[3]["work"][4] = 660
        self.assertNotIn((2, 3), self.e.possible_meetings())

    def test_unilateral_meeting_or_failure_is_not_attendance(self):
        def delta(who, other, met):
            return [who, {"type": "life", "record": {"change": "calendar", "other": other,
                                                    "attended": met, "failed": not met}}]
        rows = [delta(1, 2, False), delta(2, 1, False)]
        self.assertFalse(check_meeting({"effects": rows})[1])
        for invalid in (rows[:1], rows[:1] + [delta(2, 1, True)]):
            with self.assertRaises(ValueError):
                check_meeting({"effects": invalid})

    def test_refusal_cannot_be_relabelled_as_success(self):
        self.task.steps = [(k, OFFSET, None) for k in ("intent", "asked", "declined", "done")]
        with self.assertRaisesRegex(ValueError, "transition"):
            check_path(self.task, Log(), set())

    def test_peak_is_not_sum(self):
        rows = [dict(arm="X", metrics={"peak_week": x, "max_load": x, "met": x}) for x in (1, 2)]
        m = totals(rows, "X")
        self.assertEqual((m["peak_week"], m["max_load"], m["met"]), (2, 2, 3))

    def test_escape_story(self):
        page = story(dict(title="<h1>", seed=1, first=0, shifts=[1],
                          events=[dict(seq=5, at=0, note="<script>", kind="abc", minutes=5)]))
        self.assertNotIn("<script>", page)
        self.assertNotIn("<h1>", page)


class Core(unittest.TestCase):
    def test_new_file_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "existing"
            path.write_bytes(b"unchanged")
            r = subprocess.run([EXE, path, "57001"], cwd=ROOT, capture_output=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(path.read_bytes(), b"unchanged")

    def test_real_message_float_receipt_and_mutations(self):
        with World(EXE, 57001) as w:
            w.advance(OFFSET)
            command = dict(activity="message", who=1, text="Поможешь с ужином?")
            seq, ok = w.play(2, "57/msg", **command)
            self.assertTrue(ok)
            with self.assertRaises(ValueError):
                w.play(2, "57/msg", **command)
            for change in ("wrong", "missing", "paid", "duration"):
                _, e = deepcopy(w.log.by_seq[seq])
                a = e["actions"][0]
                if change == "wrong":
                    e["id"] = 3
                elif change == "missing":
                    a["effects"] = []
                elif change == "paid":
                    a["effects"].append([2, dict(type="cash", amount=-1)])
                else:
                    a["minutes"] -= 1
                with self.assertRaises(ValueError):
                    receipt(e, 2, "57/msg", command)
            self.assertFalse(w.play(2, "57/duplicate", **command)[1])

    def test_identical_control_and_uninterrupted(self):
        row, _ = play(EXE, 57002, "A")
        with World(EXE, 57002) as w:
            w.advance(END)
            self.assertEqual(w.log.sha.hexdigest(), row["journal"])
            self.assertEqual(w.send("digest"), row["end"])

    def test_r6_meeting_interrupted_after_booking(self):
        # The calendar counts two arrivals, then R6 dispatches work in the same slot.
        # Preserve the observed failure and exclude it from strict attendance.
        row, _ = play(EXE, 57204, "B", shared=True)
        m = row["metrics"]
        self.assertEqual(m["clash"], 1)
        self.assertEqual(m["clear_met"], m["met"] - 1)

    def test_first_policy_is_frozen(self):
        previous, _ = play(EXE, 57001, "C")
        retained, _ = play(EXE, 57001, "X", shared=True)
        self.assertEqual(previous["journal"], retained["journal"])
        self.assertEqual(previous["metrics"], retained["metrics"])

    def test_replay_original_collision_case(self):
        a = play(EXE, 57003, "D")
        b = play(EXE, 57003, "D", continuous=True)
        self.assertEqual(a, b)
        self.assertEqual(a[0]["metrics"]["clash"], 0)
        self.assertGreater(a[0]["metrics"]["done"], 0)
        self.assertGreater(a[0]["metrics"]["declined"], 0)


if __name__ == "__main__":
    unittest.main()
