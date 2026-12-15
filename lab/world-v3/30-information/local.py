"""Private view and choices. No dependency on the simulated world or audit log."""

from collections import Counter
from dataclasses import dataclass
from math import exp, fsum, log
from typing import Literal

Method = Literal["count", "sources", "cohort"]
CALL_MINUTES = 4


@dataclass(frozen=True)
class Question:
    shop: int
    start: int
    end: int

    def __post_init__(self):
        if self.start >= self.end:
            raise ValueError("empty question window")

    def active(self, at: int) -> bool:
        return self.start <= at < self.end


@dataclass(frozen=True)
class Version:
    question: Question
    issued: int
    opened: bool
    author: int | None        # author of this wording, if disclosed
    source: int | None        # attribution available to the reader, NOT the real root
    revision: int = 1

    def __post_init__(self):
        if not isinstance(self.opened, bool):
            raise ValueError("uncheckable claim")
        if not self.question.active(self.issued) or self.revision < 1:
            raise ValueError("invalid claim date or version")


@dataclass(frozen=True)
class Read:
    uid: str                  # opaque receipt, stable across replay
    speaker: int
    reader: int
    at: int
    claim: Version

    def __post_init__(self):
        if self.at < self.claim.issued:
            raise ValueError("read before publication")


@dataclass(frozen=True)
class History:
    speaker: int
    known_at: int
    correct: int
    total: int

    def __post_init__(self):
        if not 0 <= self.correct <= self.total:
            raise ValueError("invalid local history")


@dataclass(frozen=True)
class Client:
    uid: int
    history: tuple[History, ...] = ()
    free_minutes: int = 0
    phone: bool = False
    needs_job: bool = True

    def trust(self, speaker: int, at: int) -> float:
        past = [x for x in self.history if x.speaker == speaker and x.known_at <= at]
        p = (3 + sum(x.correct for x in past)) / (5 + sum(x.total for x in past))
        return min(.92, max(.50, p))


@dataclass(frozen=True)
class Observation:
    question: Question
    who: int
    at: int
    opened: bool


@dataclass(frozen=True)
class Belief:
    p_open: float
    # Receipt IDs actually used; shared by debugging and the correction experiment.
    evidence: tuple[str, ...]
    checked_at: int | None


def unique(reads, who: int, question: Question, now: int) -> tuple[Read, ...]:
    accepted = {}
    for r in reads:
        if r.reader != who or r.at > now or r.claim.question != question:
            continue
        if accepted.setdefault(r.uid, r) != r:
            raise ValueError(f"conflicting receipt {r.uid}")
    return tuple(sorted(accepted.values(), key=lambda r: (r.at, r.speaker, r.uid)))


def compact(reads: tuple[Read, ...]) -> tuple[Read, ...]:
    """Sorted, local, single-topic receipts in; at most two per attribution out.

    Keep one representative per sign of the newest version. A lone contradiction
    must survive compaction too, or an old echo could revive one side later.
    """
    latest, retained = {}, {}
    for r in reads:
        src = r.claim.source
        order = (r.claim.issued, r.claim.revision)
        if src not in latest or order > latest[src]:
            latest[src] = order
            retained[src] = {}
        if order == latest[src]:
            retained[src].setdefault(r.claim.opened, r)
    return tuple(sorted((r for pair in retained.values() for r in pair.values()),
                        key=lambda r: (r.at, r.speaker, r.uid)))


def distinct(reads: tuple[Read, ...]) -> list[Read]:
    """One witness per apparent source; anonymous hearsay gets one shared slot."""
    candidates = compact(reads)
    counts = Counter(r.claim.source for r in candidates)
    return [r for r in candidates if counts[r.claim.source] == 1]


def forecast(client: Client, question: Question, now: int, inbox: tuple[Read, ...],
             method: Method, checks: tuple[Observation, ...] = ()) -> Belief:
    if method not in ("count", "sources", "cohort"):
        raise ValueError("unknown method")
    if not question.active(now):
        return Belief(.5, (), None)
    seen = unique(inbox, client.uid, question, now)
    terms = []
    personal = [o for o in checks if o.who == client.uid and o.question == question
                and question.active(o.at) and o.at <= now]
    checked_at = max((o.at for o in personal), default=None)
    if checked_at is not None:
        signs = {o.opened for o in personal if o.at == checked_at}
        if len(signs) != 1:
            raise ValueError("inconsistent observation")
        # A direct answer supersedes older rumours in both methods. Its force decays.
        terms = [(1 if True in signs else -1) * log(24) * .5 ** ((now - checked_at) / 48)]
        seen = tuple(r for r in seen if r.claim.issued > checked_at)
    used = seen if method == "count" else distinct(seen)
    if method == "cohort":
        # Conservative pilot alternative. Synchronized independent reports can collide.
        slots = {}
        for r in sorted(used, key=lambda x: (x.at, x.speaker, x.uid)):
            slots.setdefault((r.claim.issued, r.claim.opened), r)
        used = list(slots.values())
    for r in used:
        p = .65 if method == "count" else client.trust(r.speaker, now)
        weight = log(p / (1 - p))
        if method != "count":
            weight *= .5 ** ((now - r.claim.issued) / 48)
            if r.claim.source is None:
                weight *= .5
        terms.append(weight if r.claim.opened else -weight)
    odds = max(-20., min(20., fsum(terms)))
    return Belief(1 / (1 + exp(-odds)), tuple(r.uid for r in used), checked_at)


def action(client: Client, belief: Belief, *, offer_call: bool = False) -> str:
    if not client.needs_job:
        return "idle"
    if belief.p_open >= .66:
        return "visit"
    if belief.p_open <= .40:
        return "alternative"
    if offer_call and client.phone and client.free_minutes >= CALL_MINUTES:
        return "check"
    return "defer"


def may_relay(r: Read, sender: int, to: int, at: int, available: bool) -> bool:
    return (available and r.reader == sender and to not in (sender, r.speaker)
            and r.at <= at and r.claim.question.active(at))
