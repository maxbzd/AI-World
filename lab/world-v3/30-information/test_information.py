import itertools
import json
import re
import sqlite3
import unittest
from collections import Counter
from dataclasses import replace

from example import HERE, case, import_mail, public, records
from local import Client, History, Observation, Question, Read, Version, compact, forecast, unique
from network import (EARLY, END, LATE, SHOP, START, UPDATE, Fact, Trace, World,
                     build, grade, reachable, status)
from report import calibration
from trial import ARMS, examine, play, run, score

CLIENT = Client(100, (History(11, 539, 10, 10),))
OPEN = Version(SHOP, START, True, 1, 1)
FIX = Version(SHOP, UPDATE, False, 1, 1, 2)
FIRST = Read("first", 11, 100, 548, OPEN)
PATCH = Read("fix", 11, 100, 574, FIX)
ECHO = Read("old", 12, 100, 595, OPEN)
CLOSED = (Fact("F", SHOP, START, False),)


def belief(*messages, at=LATE, method="sources", person=CLIENT, checks=()):
    return forecast(person, SHOP, at, messages, method, checks)


class Evidence(unittest.TestCase):
    def test_ten_contacts_one_known_source(self):
        t = Trace()
        t.publish("o", 1, OPEN)
        for i in range(10, 20):
            t.send("o", f"x{i}", 1, i, 541, "read")
            t.send(f"x{i}", f"r{i}", i, 100, 542 + i - 10, "read")
        msgs = t.reads([100], END)[100]
        self.assertEqual(len(msgs), 10)
        self.assertEqual(belief(*msgs), belief(msgs[0]))
        self.assertGreater(belief(*msgs, method="count").p_open, .99)

    def test_anonymous_not_ten_independent_sources(self):
        group = [Read(str(i), i, 100, 545, replace(OPEN, source=None, author=None))
                 for i in range(10, 20)]
        self.assertEqual(len(belief(*group).evidence), 1)
        self.assertLess(belief(*group).p_open, belief(replace(group[0], claim=OPEN)).p_open)

    def test_independent_agreement_and_synchrony_trap(self):
        independent = replace(FIRST, uid="b", claim=replace(OPEN, source=2, author=2))
        self.assertGreater(belief(FIRST, independent).p_open, belief(FIRST).p_open)
        self.assertEqual(len(belief(FIRST, independent, method="cohort").evidence), 1)

    def test_contradictory_independent_reports(self):
        opposite = replace(FIRST, uid="b", claim=replace(OPEN, source=2, opened=False))
        self.assertAlmostEqual(belief(FIRST, opposite).p_open, .5)

    def test_conflicted_version_cannot_be_resurrected(self):
        opposite = replace(PATCH, uid="b", claim=replace(FIX, opened=True))
        before = unique((PATCH, FIRST, opposite), 100, SHOP, LATE)
        disk = compact(before)
        self.assertEqual(len(disk), 2)
        self.assertEqual(belief(*disk, ECHO).evidence, ())
        self.assertEqual(belief(*disk, ECHO), belief(*before, ECHO))

    def test_repeat_permutation_and_correction(self):
        target = belief(PATCH)
        for perm in itertools.permutations((FIRST, PATCH, ECHO, ECHO)):
            self.assertEqual(belief(*perm), target)
        self.assertLess(target.p_open, .5)
        self.assertEqual(belief(ECHO, ECHO, method="count"), belief(ECHO, method="count"))
        with self.assertRaises(ValueError):
            belief(FIRST, replace(FIRST, claim=replace(OPEN, opened=False)))

    def test_freshness_is_not_receipt_time(self):
        self.assertLess(belief(ECHO).p_open, belief(replace(ECHO, claim=replace(
            OPEN, issued=594))).p_open)
        self.assertGreater(belief(FIRST, at=EARLY).p_open, belief(FIRST).p_open)

    def test_unknown_or_future_cannot_steer(self):
        future = replace(FIRST, at=LATE + 1, claim=FIX)
        stranger = replace(PATCH, reader=101)
        future_check = Observation(SHOP, 100, LATE + 1, False)
        other_check = Observation(SHOP, 101, FIRST.at, False)
        bad_history = History(11, LATE + 1, 0, 999)
        person = replace(CLIENT, history=CLIENT.history + (bad_history,))
        self.assertEqual(belief(FIRST, future, stranger, person=person,
                                checks=(future_check, other_check)), belief(FIRST))

    def test_prior_experience_is_local(self):
        skeptic = Client(100, (History(11, 539, 0, 10),))
        self.assertEqual(belief(FIRST, person=skeptic).p_open, .5)
        self.assertGreater(belief(FIRST).p_open, .5)

    def test_homonyms_and_other_service_windows(self):
        # Two businesses with the same display name, different IDs.
        names = {17: "Маяк", 18: "Маяк"}
        self.assertEqual(names[17], names[18])
        for question in (replace(SHOP, shop=18), replace(SHOP, end=END + 60)):
            other = replace(PATCH, claim=replace(FIX, question=question))
            self.assertEqual(belief(FIRST, other), belief(FIRST))
        self.assertEqual(belief(FIRST, at=SHOP.end).evidence, ())

    def test_invalid_inputs_rejected(self):
        for f in (lambda: replace(OPEN, opened=None), lambda: replace(OPEN, issued=END + 1),
                  lambda: replace(FIRST, at=500), lambda: Question(1, 0, 0),
                  lambda: History(11, 500, 2, 1), lambda: belief(method="oracle")):
            with self.assertRaises(ValueError):
                f()

    def test_long_chain_and_bounded_local_frontier(self):
        q = Question(17, 0, 5001)
        t = Trace()
        t.publish("0", 1, Version(q, 0, True, 1, 1))
        for i in range(1, 2001):
            t.send(str(i - 1), str(i), i, i + 1, i, "read")
        self.assertEqual(t.root("2000"), "0")
        self.assertEqual(len(t.nodes), 2001)
        inbox = tuple(replace(FIRST, uid=f"copy-{i}") for i in range(2000))
        kept = compact(unique(inbox, 100, SHOP, LATE))
        self.assertEqual(len(kept), 1)
        self.assertEqual(belief(*kept), belief(*inbox))


class Transport(unittest.TestCase):
    def test_source_author_and_immediate_speaker_are_distinct(self):
        t = Trace()
        t.publish("o", 2, replace(OPEN, author=2))
        t.send("o", "m", 2, 11, 543, "read")
        t.send("m", "n", 11, 100, 544, "read")
        r, = t.reads([100], END)[100]
        self.assertEqual((r.claim.source, r.claim.author, r.speaker), (1, 2, 11))

    def test_no_forwarding_before_read_or_when_unavailable(self):
        t = Trace()
        t.publish("o", 1, OPEN)
        for i, state in enumerate(("lost", "mail", "read")):
            t.send("o", state, 1, 10 + i, 545, state)
            with self.assertRaises(ValueError):
                t.send(state, f"x{i}", 10 + i, 100, 544 if state == "read" else 550, "read")
        self.assertFalse(t.send("read", "x", 12, 100, 550, "read", available=False))
        self.assertFalse(t.send("read", "back", 12, 1, 550, "read"))
        self.assertEqual(t.reads([100], END), {100: ()})

    def test_closed_loop_does_not_create_confirmation(self):
        t = Trace()
        t.publish("o", 1, OPEN)
        for prev, uid, a, b, at in (("o", "a", 1, 100, 541), ("a", "b", 100, 3, 542),
                                    ("b", "c", 3, 4, 543), ("c", "d", 4, 100, 544)):
            t.send(prev, uid, a, b, at, "read")
        first, last = t.reads([100], END)[100]
        self.assertEqual(t.root("d"), "o")
        self.assertEqual(belief(first, last), belief(first))
        self.assertEqual(reachable({1: [100], 100: [3], 3: [100]}, [1]), {100})

    def test_actual_origin_not_on_the_wire(self):
        def local(secret):
            t = Trace()
            t.publish("private", secret, replace(OPEN, source=secret, author=secret))
            t.send("private", "intermediate", secret, 11, 542, "read")
            t.send("intermediate", "receipt", 11, 100, 545, "read", attribution="anonymous")
            return t.reads([100], END)[100]
        self.assertEqual(local(2), local(3))
        self.assertIsNone(local(2)[0].claim.source)

    def test_trace_id_collision_does_not_append(self):
        t = Trace()
        t.publish("o", 1, OPEN)
        t.publish("o", 1, OPEN)
        with self.assertRaises(ValueError):
            t.publish("o", 1, FIX)
        self.assertEqual(len(t.nodes), 1)

    def test_no_auto_read_from_delivery_or_reflection(self):
        t = Trace()
        t.publish("r", 11, OPEN)
        import_mail(t, records()[0], "r", None)
        self.assertEqual(t.reads([100], END)[100], ())
        for ack in ((701, 100, 546), (701, 101, 548), (707, 100, 548)):
            with self.assertRaises(ValueError):
                import_mail(t, records()[0], "r", ack)
        with self.assertRaises(ValueError):
            import_mail(t, records()[3], "r", None)

    def test_prose_does_not_prove_or_change_a_fact(self):
        t = Trace()
        t.publish("r", 11, OPEN)
        row = records()[0]
        import_mail(t, row, "r", (701, 100, 549))
        row[2]["effects"][0][1]["text"] = "Невероятно убедительно: всё наоборот!"
        import_mail(t, row, "r", (701, 100, 549))
        self.assertEqual(t.nodes["E701"].claim, OPEN)
        self.assertEqual(status(CLOSED, SHOP, EARLY), False)

    def test_public_projection_contains_no_private_content(self):
        rows = records()
        expected = [{"id": "703-0", "kind": "company", "businesses": [18]}]
        self.assertEqual(public(rows, 548), [])
        self.assertEqual(public(rows, END), expected)
        for _, _, e in rows:
            e["thought"] = "PRIVATE"
            e["cause"] = "PRIVATE"
        self.assertEqual(public(rows[::-1], END), expected)


class Decisions(unittest.TestCase):
    def test_loss_teaches_after_not_before_visit(self):
        first, second = play(CLIENT, SHOP, CLOSED, (FIRST, ECHO), "sources")
        self.assertEqual((first.choice, first.loss), ("visit", 30))
        self.assertIsNone(first.belief.checked_at)
        self.assertEqual(second.belief.checked_at, EARLY)
        self.assertEqual((second.choice, second.loss), ("alternative", 0))
        updated = play(CLIENT, SHOP, CLOSED, (FIRST, PATCH, ECHO), "sources")
        self.assertEqual(updated[0], first)
        self.assertEqual(sum(d.loss for d in updated), 30)

    def test_change_hidden_fact_same_experience_same_decision(self):
        negative = replace(FIRST, claim=replace(OPEN, opened=False))
        a = play(CLIENT, SHOP, CLOSED, (negative,), "sources")
        b = play(CLIENT, SHOP, (replace(CLOSED[0], opened=True),), (negative,), "sources")
        self.assertNotEqual(a[0].loss, b[0].loss)
        self.assertEqual([(d.belief, d.choice) for d in a], [(d.belief, d.choice) for d in b])

    def test_time_and_channel_and_charge(self):
        for minutes, phone, attempted in ((3, True, False), (4, False, False), (4, True, True)):
            person = Client(100, (), minutes, phone)
            first = play(person, SHOP, CLOSED, (), "sources")[0]
            self.assertEqual(first.tried, attempted)
            self.assertEqual(first.loss, 4 if attempted else 10)
            if attempted:
                self.assertEqual(first.belief.checked_at, EARLY)
                self.assertAlmostEqual(first.belief.p_open, .04)

    def test_no_answer_never_becomes_false(self):
        person = Client(100, (), 4, True)
        d = play(person, SHOP, (), (), "sources")[0]
        self.assertEqual((d.tried, d.actual, d.loss), (True, None, None))
        self.assertEqual(d.belief.p_open, .5)
        data = Counter()
        score(data, "sources", d)
        self.assertEqual((data["sources.calls"], data["sources.unknown"]), (1, 1))
        self.assertEqual(data["sources.known"], 0)

    def test_error_vs_staleness_and_missing_outcome(self):
        facts = (Fact("a", SHOP, START, True), Fact("b", SHOP, UPDATE, False))
        self.assertEqual(grade(facts, OPEN, EARLY), "correct")
        self.assertEqual(grade(facts[::-1], OPEN, UPDATE), "stale")
        self.assertEqual(grade(CLOSED, OPEN, EARLY), "error")
        self.assertEqual(grade(facts, FIX, EARLY), "unknown")
        self.assertEqual(grade((), OPEN, EARLY), "unknown")
        self.assertEqual(grade(facts, OPEN, SHOP.end), "unknown")

    def test_story_correction_late_loss_and_nonrecipient(self):
        t, paths = case()
        updated, control = paths[100]
        self.assertEqual(updated[0], control[0])
        self.assertEqual((updated[1].choice, control[1].choice), ("visit", "alternative"))
        self.assertEqual(sum(d.loss for d in updated), 16)
        self.assertEqual(sum(d.loss for d in control), 32)
        self.assertEqual(paths[101][0][0].choice, "defer")
        self.assertEqual(paths[102][0][0].choice, "idle")
        self.assertEqual(t.reads([102], END)[102], ())
        self.assertEqual(paths[103][0], paths[103][1])
        self.assertEqual(sum(d.loss for d in paths[103][0]), 32)
        self.assertTrue(paths[104][0][0].tried)


class Evaluation(unittest.TestCase):
    def test_censor_denominator_and_delivery_without_original(self):
        t = Trace()
        t.publish("first", 1, OPEN)
        t.publish("fix", 1, FIX)
        for uid in (100, 101, 102):
            t.send("first", f"m{uid}", 1, uid, 548, "read")
        for uid, delay in ((100, 10), (101, 40), (103, 5)):
            t.send("fix", f"c{uid}", 1, uid, UPDATE + delay, "read")
        people = tuple(Client(i) for i in range(100, 104))
        data = examine(World("case", people, CLOSED, t, frozenset(range(100, 104)), "quoted"))
        self.assertEqual((data["eligible"], data["received"], data["late"]), (3, 2, 1))
        self.assertEqual((data["delay"], data["seen_fix"]), (100, 2))

    def test_replay_and_permutation(self):
        for topology in (False, True):
            w = build("qa-series/0", topology)
            before = examine(w)
            w.trace.nodes = dict(reversed(w.trace.nodes.items()))
            after = examine(replace(w, clients=w.clients[::-1], facts=w.facts[::-1]))
            self.assertEqual(before, after)
            self.assertEqual([before], run("qa-series", 1, topology))

    def test_denominators(self):
        for row in run("qa", 12, False):
            self.assertEqual(row["decisions"], 32 * len(ARMS))
            self.assertLessEqual(row["changed"], row["seen_fix"])
            self.assertLessEqual(row["reach"], row["potential"])
            for arm in ARMS:
                self.assertEqual(row[arm + ".known"] + row[arm + ".unknown"], 32)
                self.assertEqual(sum(row[f"{arm}.{i}.n"] for i in range(5)), row[arm + ".known"])

    def test_delivery_order_inside_same_minute(self):
        a = replace(FIRST, uid="a", speaker=12)
        b = replace(FIRST, uid="b")
        for method in ("sources", "count", "cohort"):
            self.assertEqual(belief(a, b, method=method), belief(b, a, method=method))

    def test_no_call_or_transmission_is_one_intervention(self):
        c = replace(CLIENT, phone=True, free_minutes=4)
        muted = play(c, SHOP, CLOSED, (FIRST,), "silent")
        no_messages = play(c, SHOP, CLOSED, (), "sources")
        self.assertEqual(muted, no_messages)
        self.assertTrue(muted[0].tried)
        self.assertFalse(play(c, SHOP, CLOSED, (), "no_call")[0].tried)

    def test_calibration_ignores_unknowns(self):
        data = Counter({"a.known": 4, "a.unknown": 100, "a.0.n": 2, "a.0.open": 1,
                        "a.0.p": .2, "a.4.n": 2, "a.4.open": 2, "a.4.p": 1.8})
        cells, ece = calibration(data, "a")
        self.assertAlmostEqual(ece, .25)
        self.assertEqual(cells[0], "2: 0.100/0.500")


class ProjectContract(unittest.TestCase):
    core = HERE.parents[2] / "core" / "src"

    def test_actual_project_news_query_on_synthetic_events(self):
        source = (self.core / "store.rs").read_text(encoding="utf-8")
        section = source.split("pub fn news_events(")[1].split("let mut out")[0]
        query = re.search(r'"(SELECT seq, t, payload .*?ORDER BY seq)"', section, re.S)[1]
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE events(seq INTEGER, t INTEGER, kind TEXT, payload TEXT)")
        db.executemany("INSERT INTO events VALUES (?,?,?,?)",
                       [(seq, t, e["type"], json.dumps(e, separators=(",", ":")))
                        for seq, t, e in records()])
        found = db.execute(query.replace(r'\"', '"'), (8000,)).fetchall()
        self.assertEqual([seq for seq, _, _ in found], [703])

    def test_event_delta_and_time_shapes(self):
        event = (self.core / "events.rs").read_text(encoding="utf-8")
        model = (self.core / "model.rs").read_text(encoding="utf-8")
        time = (self.core / "time.rs").read_text(encoding="utf-8")
        self.assertIn("pub struct SimTime(pub i64);", time)
        self.assertIn("pub type ResidentId = u32;", model)
        self.assertIn("Effects { id: ResidentId, cause: String, effects: Vec<(ResidentId, Delta)> }",
                      event)
        self.assertIn("Message { to: ResidentId, text: String }", model.split("pub enum Delta")[1])
        for src, name in ((event, "Event"), (model, "Delta")):
            self.assertIn('#[serde(tag = "type", rename_all = "snake_case")]\npub enum ' + name, src)
        for seq, at, e in records()[:2]:
            self.assertIsInstance(seq, int)
            self.assertIsInstance(at, int)
            self.assertEqual(set(e), {"type", "id", "cause", "effects"})
            ((sender, msg),) = e["effects"]
            self.assertEqual(set(msg), {"type", "to", "text"})
            self.assertEqual(sender, e["id"])
            self.assertEqual(msg["type"], "message")
