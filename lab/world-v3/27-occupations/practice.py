"""Observation, recognition and worker-side decisions; no job catalogue or world keys."""
from dataclasses import dataclass
from statistics import median_low

from ledger import DAY, Payment, require

WINDOW = 14
LESSON_COST = 120
ORDER_RESERVE = 136  # counter or accept (4), two deliveries (64 each), possible cancel (4)


@dataclass(frozen=True)
class Work:
    need: str
    result: str
    operations: frozenset[str]
    skills: frozenset[str]
    audience: str
    degree: int = 0  # supplied by the caller, never inferred from a job title

    def __post_init__(self):
        require(type(self.degree) is int and 0 <= self.degree <= 4, "invalid degree level")
        require(all((self.need, self.result, self.operations, self.skills, self.audience))
                and all(self.operations | self.skills), "partial description")


@dataclass(frozen=True)
class Proof:
    """Side observation, bound to one inspected delivery, not to its text."""
    deal: int
    worker: int
    delivery: int
    inspected_at: int
    requested: Work
    executed: frozenset[str]
    observed_result: str

    def identifies(self, p: Payment):
        c = p.contract
        return (self.deal == p.deal and self.worker == c.worker
                and self.delivery == c.delivery and c.delivered_at is not None
                and c.delivered_at <= self.inspected_at <= p.at
                and self.executed == self.requested.operations
                and self.observed_result == self.requested.result)


@dataclass(frozen=True)
class Method:
    variant: str = "B"
    threshold: int = 6
    days: int = 3

    def matches(self, a, b):
        if self.variant == "C":
            return False
        if self.variant == "A":
            return a.result == b.result
        require(self.variant == "B", "unknown recognizer")
        # Cross-multiply so that matches on the boundary do not depend on floats.
        op, sk = len(a.operations | b.operations), len(a.skills | b.skills)
        fixed = 2 * (a.need == b.need) + (a.audience == b.audience) + (a.result == b.result)
        return (fixed * op * sk + 2 * len(a.operations & b.operations) * sk
                + 2 * len(a.skills & b.skills) * op >= self.threshold * op * sk)


@dataclass(frozen=True)
class Profile:
    worker: int
    work: Work
    records: tuple[Payment, ...]
    stable: bool

    @property
    def sources(self):
        return tuple(p.seq for p in self.records)

    @property
    def minutes(self):
        return sum(p.contract.minutes for p in self.records)

    @property
    def usual_fee(self):
        return median_low(p.contract.fee for p in self.records) if self.records else None


def distinct_demand(records, minimum):
    return (len({p.contract.buyer for p in records}) >= 2
            and len({p.at // DAY for p in records}) >= minimum)


def profile(book, proofs, worker, work, method, day, through):
    """Only previous calendar days; use the prefix available when making a choice."""
    rows = []
    for p in book.paid:
        if p.seq > through or p.contract.worker != worker or not 0 < day - p.at // DAY <= WINDOW:
            continue
        proof = proofs.get(p.contract.delivery)
        if proof and proof.identifies(p) and method.matches(work, proof.requested):
            rows.append(p)
    return Profile(worker, work, tuple(rows), distinct_demand(rows, method.days))


def scheduled(pattern, day):
    if pattern == "shifts":
        return 660 if day % 4 < 2 else 0
    weekday = (day + 1) % 7  # SimTime day 0: Tuesday
    minutes = {"full_time": 480, "part_time": 240, "freelance": 0}[pattern]
    return minutes if weekday < 5 else 0


@dataclass(frozen=True)
class Lesson:
    day: int
    through: int
    source: Profile
    student: int


@dataclass(frozen=True)
class Worker:
    id: int
    title: str
    skills: frozenset[str]
    schedule: str
    floor: int
    degree: int = 0
    adult: bool = True
    may_work: bool = True

    def available(self, day, busy):
        # Lab envelope after rest. A day has only one budget, even for two side jobs.
        return max(0, 720 - scheduled(self.schedule, day) - busy)

    def bid(self, day, busy, history, lesson=None):
        work = history.work
        if (history.worker != self.id or not self.adult or not self.may_work
                or self.degree < work.degree or self.available(day, busy) < ORDER_RESERVE):
            return None
        if not self.skills.issuperset(work.skills):
            if not lesson or lesson.student != self.id or lesson.day >= day:
                return None
            taught = lesson.source.work
            if (taught.operations, taught.skills, taught.need) != (
                    work.operations, work.skills, work.need):
                return None
        if history.stable:
            return max(self.floor, history.usual_fee) + 10
        return self.floor

    def study(self, day, busy, source, through, *, access, wants):
        if (not access or not wants or not source.stable or source.worker == self.id
                or not source.records or max(source.sources) > through
                or any(not 0 < day - p.at // DAY <= WINDOW for p in source.records)
                or self.available(day, busy) < LESSON_COST
                or len(source.work.skills - self.skills) != 1
                or not self.skills.intersection(source.work.skills)):
            return None
        return Lesson(day, through, source, self.id)
