"""Authenticated-by-channel metadata is optional. No adjudicator or trace access."""

from collections import defaultdict
from dataclasses import dataclass
from math import exp, fsum, log

from local import (Belief, Client, Observation, Question, Read, Version, distinct, forecast,
                   unique)


@dataclass(frozen=True)
class Stamp:
    """Metadata FROM THE CHANNEL, never parsed from the contents of a message.

    A line identifies versions of one publication/observation. It does not
    certify the version's truth or independence of anything beyond that line.
    """
    line: str
    question: Question
    issued: int
    revision: int
    opened: bool

    def __post_init__(self):
        if not self.line:
            raise ValueError("empty lineage")

    @classmethod
    def issue(cls, line: str, claim: Version):
        return cls(line, claim.question, claim.issued, claim.revision, claim.opened)

    def binds(self, claim: Version):
        return (self.question, self.issued, self.revision, self.opened) == (
            claim.question, claim.issued, claim.revision, claim.opened)


@dataclass(frozen=True)
class Envelope:
    read: Read
    attestation: Stamp | None = None

    def __post_init__(self):
        if self.attestation is not None and not self.attestation.binds(self.read.claim):
            raise ValueError("attestation does not bind this version")

    @property
    def at(self):
        return self.read.at


def predict(client: Client, question: Question, now: int, inbox: tuple[Envelope, ...],
            checks: tuple[Observation, ...] = (), *, use_stamps: bool) -> Belief:
    if not question.active(now):
        return Belief(.5, (), None)
    by_id = {}
    for packet in inbox:
        r = packet.read
        if r.reader != client.uid or r.at > now or r.claim.question != question:
            continue
        if by_id.setdefault(r.uid, packet) != packet:
            raise ValueError(f"conflicting envelope {r.uid}")
    seen = unique((p.read for p in by_id.values()), client.uid, question, now)
    personal = forecast(client, question, now, (), "sources", checks)
    signed, unsigned = defaultdict(list), []
    for read in seen:
        if personal.checked_at is not None and read.claim.issued <= personal.checked_at:
            continue
        stamp = by_id[read.uid].attestation
        if use_stamps and stamp is not None:
            signed[stamp.line].append(read)
        else:
            unsigned.append(read)

    def weight(r):
        p = client.trust(r.speaker, now)
        unknown = .5 if r.claim.source is None else 1.
        return log(p / (1 - p)) * .5 ** ((now - r.claim.issued) / 48) * unknown

    def pair(r):
        return (r.claim.issued, r.claim.revision)

    evidence = []
    for received in signed.values():
        latest = max(map(pair, received))
        newest = [r for r in received if pair(r) == latest]
        if len({r.claim.opened for r in newest}) == 1:
            representative = newest[0]
            strength = weight(representative)
            if strength:
                evidence.append((representative, strength))

    anchored = {r.claim.opened for r, _ in evidence}
    best = {}
    for r in distinct(tuple(unsigned)):
        if r.claim.opened not in anchored:
            strength = weight(r)
            if strength > best.get(r.claim.opened, (None, 0.))[1]:
                best[r.claim.opened] = (r, strength)
    evidence.extend(best.values())
    evidence.sort(key=lambda pair: (pair[0].at, pair[0].speaker, pair[0].uid))

    # Unknown evidence stays uncertain; the cap never asserts that records are duplicates.
    terms = [w if r.claim.opened else -w for r, w in evidence]
    terms.append(log(personal.p_open / (1 - personal.p_open)))
    odds = max(-20., min(20., fsum(terms)))
    return Belief(1 / (1 + exp(-odds)), tuple(r.uid for r, _ in evidence), personal.checked_at)
