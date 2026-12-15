import itertools
import unittest
from dataclasses import replace
from unittest.mock import patch

from followup import (counterfactual, infer, pair_views, sample, series, strategy)
from local import Client, History, Observation, Read, Version
from network import EARLY, END, LATE, SHOP, START, UPDATE, Fact, build
from provenance import Envelope, Stamp, predict
from stamp_channel import StampChannel
from trial import simulate

OPEN = Version(SHOP, START, True, 1, 1)
FIX = Version(SHOP, UPDATE, False, 1, 1, 2)
CLIENT = Client(100, (History(11, START - 1, 9, 10), History(12, START - 1, 8, 10)),
                free_minutes=4, phone=True)


def envelope(uid, speaker, *, claim=OPEN, stamp=None, at=START + 9):
    r = Read(uid, speaker, CLIENT.uid, at, claim)
    return Envelope(r, Stamp.issue(stamp, claim) if stamp else None)


def with_lineage(*packets, now=LATE, checks=(), use_stamps=True):
    return predict(CLIENT, SHOP, now, packets, checks, use_stamps=use_stamps)


class Provenance(unittest.TestCase):
    def test_observational_equivalence_without_attestation(self):
        for i in range(12):
            person, _, shared, independent = pair_views(f"qa-lineage/{i}", 0.)
            self.assertEqual(shared, independent)
            for mode in ("count", "cohort", "sources", "bounded", "linked"):
                self.assertEqual(infer(mode, person, EARLY, shared),
                                 infer(mode, person, EARLY, independent))
            self.assertEqual(len(infer("sources", person, EARLY, shared).evidence), 2)
            self.assertEqual(len(infer("cohort", person, EARLY, independent).evidence), 1)

    def test_carried_proof_distinguishes_simultaneous_independents(self):
        person, _, shared, independent = pair_views("qa-lineage", 1.)
        self.assertEqual(len(infer("linked", person, EARLY, shared).evidence), 1)
        self.assertEqual(len(infer("linked", person, EARLY, independent).evidence), 2)
        self.assertEqual(tuple(e.read for e in shared), tuple(e.read for e in independent))
        self.assertEqual(len(infer("bounded", person, EARLY, independent).evidence), 1)

    def test_redaction_in_middle_is_not_healed_by_tracing_root(self):
        channel = StampChannel("qa", 0.)
        channel.publish("origin", 1, OPEN)
        channel.send("origin", "mid", 1, 11, 546, "read")
        channel.chance = 1.
        with patch.object(channel, "root", side_effect=AssertionError("audit lookup")):
            channel.send("mid", "given", 11, 100, 548, "read")
            (packet,) = channel.envelopes((100,), LATE)[100]
            self.assertIsNone(packet.attestation)
            self.assertTrue(with_lineage(packet).evidence)

    def test_stamp_not_reassigned_when_issue_time_revision_topic_or_sign_changed(self):
        a = envelope("a", 11, stamp="origin")
        for v in (replace(OPEN, question=replace(SHOP, shop=18)),
                  replace(OPEN, issued=START + 1), replace(OPEN, revision=2),
                  replace(OPEN, opened=False)):
            with self.assertRaises(ValueError):
                Envelope(replace(a.read, claim=v), a.attestation)
        self.assertEqual(a.attestation, Stamp.issue("origin", replace(OPEN, source=99)))

    def test_many_unlabeled_echoes_cannot_manufacture_two_positive_terms(self):
        before = with_lineage(envelope("a", 11))
        clones = [envelope(str(i), i, claim=replace(OPEN, source=i, issued=START + i - 20))
                  for i in range(20, 25)]
        after = with_lineage(envelope("a", 11), *clones)
        self.assertEqual(before, after)

    def test_no_amplification_when_same_sign_unmarked_might_be_duplicate(self):
        signed = envelope("a", 11, stamp="line")
        unsigned = envelope("b", 12, claim=replace(OPEN, source=2))
        self.assertEqual(with_lineage(signed, unsigned), with_lineage(signed))
        actual_other = envelope("b", 12, claim=replace(OPEN, source=2), stamp="other")
        self.assertGreater(with_lineage(signed, actual_other).p_open, with_lineage(signed).p_open)

    def test_metadata_does_not_make_a_false_bulletin_true(self):
        a = envelope("a", 11, stamp="publication-1")
        b = envelope("b", 12, stamp="publication-2", claim=replace(OPEN, source=2))
        world = (Fact("F", SHOP, START, False),)
        first = simulate(CLIENT, SHOP, world, (a, b), strategy("linked"))[0]
        self.assertEqual(len(first.belief.evidence), 2)
        self.assertGreater(first.belief.p_open, .8)
        self.assertEqual((first.actual, first.loss), (False, 30))

    def test_correction_does_not_resurrect_or_jump_from_one_line_to_another(self):
        a = envelope("a", 11, stamp="series")
        fixed = envelope("fix", 12, stamp="series", at=UPDATE + 1, claim=FIX)
        older = replace(a, read=replace(a.read, uid="again", at=LATE - 1))
        b = envelope("b", 12, stamp="independent", claim=replace(OPEN, source=2))
        for perm in itertools.permutations((a, fixed, older, b)):
            updated = with_lineage(*perm)
            self.assertEqual(updated, with_lineage(fixed, b))
            self.assertEqual(set(updated.evidence), {"fix", "b"})

    def test_inconsistent_signed_latest_version_abstains_and_replay_dedups(self):
        a = envelope("a", 11, stamp="same", at=UPDATE + 1, claim=FIX)
        b = envelope("b", 12, stamp="same", at=UPDATE + 1, claim=replace(FIX, opened=True))
        self.assertEqual(with_lineage(a, b).p_open, .5)
        self.assertEqual(with_lineage(a, a), with_lineage(a))
        with self.assertRaises(ValueError):
            with_lineage(a, replace(a, attestation=None))

    def test_no_invisible_or_future_candidate_evidence(self):
        a = envelope("a", 11, stamp="seen")
        future = envelope("b", 12, stamp="future", claim=FIX, at=LATE + 1)
        adjacent = replace(future, read=replace(future.read, reader=101, at=LATE - 1))
        wrong_topic = envelope("wrong", 12, stamp="seen",
                               claim=replace(OPEN, question=replace(SHOP, shop=18)))
        self.assertEqual(with_lineage(a, future, adjacent, wrong_topic), with_lineage(a))
        self.assertEqual(with_lineage(a, checks=(Observation(SHOP, 100, LATE, False),)).evidence,
                         ())

    def test_unread_has_no_visible_attestation(self):
        t = StampChannel("qa", 1.)
        t.publish("root", 1, OPEN)
        t.send("root", "mail", 1, 100, START + 8, "mail")
        t.send("root", "lost", 1, 101, START + 9, "lost")
        self.assertEqual(t.envelopes((100, 101), END), {100: (), 101: ()})


    def test_hidden_world_state_does_not_change_linked_choice(self):
        a = envelope("a", 11, stamp="series", claim=replace(OPEN, opened=False))
        for reserves in (False, True):
            one = simulate(CLIENT, SHOP, (Fact("F", SHOP, START, False),), (a,),
                           strategy("linked"), reserve=reserves)
            two = simulate(CLIENT, SHOP, (Fact("F", SHOP, START, True),), (a,),
                           strategy("linked"), reserve=reserves)
            self.assertNotEqual(one[0].loss, two[0].loss)
            self.assertEqual([(d.choice, d.belief) for d in one],
                             [(d.choice, d.belief) for d in two])

    def test_same_late_reply_can_never_be_used_for_earlier_corroboration(self):
        ack = envelope("a", 11, stamp="series", at=LATE + 1)
        self.assertEqual(with_lineage(ack), with_lineage())


class Reserves(unittest.TestCase):
    def test_two_historical_counterexamples(self):
        # Previously observed cases: regressions, not part of the new series.
        for i, who in ((66, 115), (174, 108)):
            name = f"test/{i}"
            world = build(name, False, transport=StampChannel(name, 0.))
            c, = (c for c in world.clients if c.uid == who)
            inbox = world.trace.envelopes((who,), END)[who]
            old = counterfactual(world, c, inbox, "sources")[1]
            new = counterfactual(world, c, inbox, "sources-reserve")[1]
            self.assertEqual((old.choice, old.loss), ("defer", 10))
            self.assertTrue(new.reserved)
            self.assertEqual(new.loss, 4)
            self.assertNotEqual(new.choice, "defer")

    def test_projection_does_not_observe_future_inbox_or_reputation(self):
        # The sound branch runs exactly the same until the call comes back.
        before = envelope("a", 11)
        future = envelope("x", 12, claim=replace(OPEN, opened=False), at=EARLY - 1)
        next_history = History(11, EARLY, 0, 100)
        client = replace(CLIENT, history=CLIENT.history + (next_history,))
        trace = []
        facts = (Fact("F", SHOP, START, True),)

        def audit(c, q, at, delivered, checked):
            trace.append((at, tuple(m.read.uid for m in delivered), c.history))
            return strategy("sources")(c, q, at, delivered, checked)

        simulate(client, SHOP, facts, (before, future), audit, reserve=True)
        self.assertEqual(trace[:3], [
            (EARLY - 4, ("a",), CLIENT.history),
            (EARLY, ("a",), CLIENT.history),
            (EARLY, ("a", "x"), client.history),
        ])

    def test_budget_and_actual_call_channel_no_exception_for_reserve(self):
        name = "test/66"
        world = build(name, False, transport=StampChannel(name, 0.))
        client = next(c for c in world.clients if c.uid == 115)
        box = world.trace.envelopes((client.uid,), END)[client.uid]
        assert counterfactual(world, client, box, "sources-reserve")[1].reserved
        for blocked in (replace(client, phone=False), replace(client, free_minutes=3)):
            proposed = counterfactual(world, blocked, box, "sources-reserve")
            self.assertFalse(any(d.tried for d in proposed))

    def test_extra_reservation_can_waste_minutes_even_with_available_phone(self):
        name = "test/66"
        world = build(name, False, transport=StampChannel(name, 0.))
        client = next(c for c in world.clients if c.uid == 115)
        box = world.trace.envelopes((client.uid,), END)[client.uid]
        imminent = Envelope(Read("late", 16, client.uid, LATE - 1,
                                 Version(SHOP, LATE - 1, True, 1, 1, 3)))
        old = counterfactual(world, client, box + (imminent,), "sources")[1]
        new = counterfactual(world, client, box + (imminent,), "sources-reserve")[1]
        self.assertEqual((old.choice, new.choice), ("visit", "visit"))
        self.assertTrue(new.reserved)
        self.assertEqual((old.loss, new.loss), (0, 4))

    def test_unanswered_reservation_is_not_fabricated_evidence(self):
        name = "test/66"
        world = build(name, False, transport=StampChannel(name, 0.))
        client = next(c for c in world.clients if c.uid == 115)
        box = world.trace.envelopes((client.uid,), END)[client.uid]
        uncertain = replace(world, facts=world.facts + (Fact("Unknown", SHOP, LATE, None),))
        new = counterfactual(uncertain, client, box, "sources-reserve")[1]
        self.assertTrue(new.reserved)
        self.assertIsNone(new.actual)
        self.assertIsNone(new.belief.checked_at)
        self.assertIsNone(new.loss)
        self.assertEqual(new.choice, "defer")


class Paired(unittest.TestCase):
    def test_output_replay_and_transport_is_not_changed_by_stamp_availability(self):
        name = "lineage-qa"
        a = build(name, False, transport=StampChannel(name, 0.))
        b = build(name, False, transport=StampChannel(name, 1.))
        self.assertEqual(a.trace.nodes, b.trace.nodes)
        self.assertEqual(a.clients, b.clients)
        for x in (a, b):
            rows, _, before = sample(x)
            x.trace.nodes = dict(reversed(x.trace.nodes.items()))
            replay, _, after = sample(replace(x, clients=x.clients[::-1]))
            self.assertEqual((rows, before), (replay, after))
        self.assertEqual(len(list(series("lineage-qa-only", 3, True))), 3)
