"""Artificial scheduling workshop. No DB, no writes to the game, no natural estimates."""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import hashlib
import json
from typing import Protocol

from trace56 import require

DAY = 1440
SLOT = 15                         # synthetic minutes, not processor time
CAP = 4
TRIAL_COST = 120                  # all money in minor units
BIND = "relocate"
METHODS = ("last_job", "last_part", "scarce", "light", BIND)
MODES = ("self", "withdrawn", "label", "garbled", "shown", "builtin")
Plan = tuple[int, ...]
Choices = tuple[tuple[int, ...], ...]


class Job(Protocol):
    family: str

    def allowed(self, i: int, j: int) -> bool: ...


@dataclass(frozen=True)
class Repair:
    """Four items and one of each replacement part."""
    sockets: tuple[str, ...]
    parts: str = "ABCD"
    family = "care"

    def allowed(self, i, j):
        return self.parts[j] in self.sockets[i]


@dataclass(frozen=True)
class Errands:
    """Four client windows; each messenger run can serve just one address."""
    windows: tuple[tuple[int, int], ...]
    arrivals: tuple[int, ...]
    family = "city"

    def allowed(self, i, j):
        start, end = self.windows[i]
        return start <= self.arrivals[j] <= end


@dataclass(frozen=True)
class Mix:
    """Four cuts, each needs enough footage and a clearance for its channel."""
    cues: tuple[tuple[int, str], ...]
    clips: tuple[tuple[int, str], ...]
    family = "creative"

    def allowed(self, i, j):
        duration, channel = self.cues[i]
        length, rights = self.clips[j]
        return duration <= length and channel in rights


def choices(task: Job) -> Choices:
    return tuple(tuple(j for j in range(4) if task.allowed(i, j)) for i in range(4))


def acceptable(task: Job, plan: Plan) -> bool:
    # Client re-checks the original request, not solver scores or algorithm labels.
    return (len(plan) == 4 and all(type(j) is int for j in plan)
            and set(plan) == set(range(4)) and all(task.allowed(i, j) for i, j in enumerate(plan)))


def propose(rows: Choices, how: str) -> Plan:
    """All recipes, including relocation, are available to independent search."""
    require(how in ("first", *METHODS), "unknown method")
    jobs = list(range(4))
    if how == "last_job":
        jobs.reverse()
    if how == "scarce":
        jobs.sort(key=lambda i: len(rows[i]))
    assigned = {}

    def place(i: int, seen: set[int]):
        slots = rows[i]
        if how == "last_part":
            slots = reversed(slots)
        if how == "light":
            slots = sorted(slots, key=lambda j: sum(j in options for options in rows))
        for j in slots:
            if j not in seen:
                seen.add(j)
                if j not in assigned or (how == BIND and place(assigned[j], seen)):
                    assigned[j] = i
                    return True
        return False

    for i in jobs:
        place(i, set())
    positions = {v: k for k, v in assigned.items()}
    return tuple(positions.get(i, -1) for i in range(4))


@dataclass(frozen=True)
class Need:
    key: str
    client: int
    at: int
    task: Job
    budget: int = 25000
    value: int = 30000
    patience: int = 240

    @property
    def deadline(self):
        return self.at + self.patience


@dataclass(frozen=True)
class Bidder:
    who: int
    ask: int
    reserve_per_min: int   # alternative occupation, not actual income
    free_min: int = 65


@dataclass(frozen=True)
class Match:
    need: Need
    pool: tuple[Bidder, ...]
    state: str
    chosen: Bidder | None = None
    willing: tuple[int, ...] = ()

    def fingerprint(self):
        # Stable identifier for replay, not a signature against a malicious author.
        data = json.dumps([self.need.task.family, asdict(self)], sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(data.encode()).hexdigest()

    @property
    def accepted(self):
        require(self.chosen is not None, "no signed order")
        return self.need.at + 25


def tender(need: Need, pool: tuple[Bidder, ...]) -> Match:
    require(need.at >= 0 and need.key.strip() and min(need.value, need.budget) >= 0,
            "invalid need")
    require(len({b.who for b in pool}) == len(pool)
            and all(b.who != need.client and b.ask > 0 and b.reserve_per_min >= 0 for b in pool),
            "invalid worker pool")
    if acceptable(need.task, propose(choices(need.task), "first")):
        return Match(need, pool, "self_help")
    if min(need.value, need.budget) <= 0 or need.patience < 25 + SLOT * CAP + 10:
        return Match(need, pool, "no_request")
    duration = 5 + SLOT * CAP
    bids = [b for b in pool if b.free_min >= duration
            and b.ask >= duration * b.reserve_per_min + TRIAL_COST * CAP]
    priced = [b for b in bids if b.ask <= min(need.budget, need.value)]
    chosen = min(priced, key=lambda b: (b.ask, b.who), default=None)
    state = "signed" if chosen else ("buyer_declined" if bids else "workers_declined")
    return Match(need, pool, state, chosen, tuple(b.who for b in bids))


@dataclass(frozen=True)
class Run:
    signed: Match
    contract: str
    origin: str | None
    mode: str
    ranking: tuple[str, ...]
    start: int
    trials: tuple[str, ...]
    delivery: Plan
    status: str
    # Explicit buyer/worker entries; an invalid invoice must not count as a job.
    transfers: tuple[tuple[str, int, int], ...]

    @property
    def slots(self):
        return len(self.trials) + int(self.mode in ("label", "garbled", "shown"))

    @property
    def decision(self):
        return self.start + self.slots * SLOT + 10

    @property
    def worker_min(self):
        return 5 + SLOT * self.slots

    @property
    def gross(self):
        return self.signed.chosen.ask if self.status == "paid" else 0

    @property
    def net(self):
        return self.gross - TRIAL_COST * self.slots


def order(mode, ranking, recipe=None):
    require(mode in MODES and tuple(sorted(ranking)) == tuple(sorted(METHODS)), "bad agenda")
    if mode in ("shown", "garbled"):
        require(recipe in METHODS, "no recipe")
        # An incorrect operation does not disallow independent recovery.
        tip = recipe if mode == "shown" else ("last_part" if recipe != "last_part" else "last_job")
        return (tip, *(m for m in ranking if m != tip))[:CAP-1]
    if mode == "builtin":
        return (BIND, *(m for m in ranking if m != BIND))[:CAP]
    return ranking[:CAP - int(mode == "label")]


def play(signed, start, ranking=METHODS, mode="self", source=None):
    task, worker = signed.need, signed.chosen
    require(signed == tender(task, signed.pool) and worker is not None
            and signed.accepted <= start < task.deadline, "invalid agreement or time")
    recipe = None
    origin = None
    if mode in ("shown", "garbled", "label", "withdrawn"):
        require(source is not None, "no demonstration")
        validate(source)
        origin = hashlib.sha256(json.dumps(asdict(source), sort_keys=True).encode()).hexdigest()
        src = source.signed
        require(source.status == "paid" and source.mode == "self"
                and src.need.client == worker.who and src.chosen.who != task.client
                and task.key != src.need.key and task.task.family != src.need.task.family
                and signed.accepted < src.need.at < source.decision <= start, "inadmissible source")
        if mode in ("shown", "garbled"):
            recipe = source.trials[-1]  # method only: no positions, result or customer data
    else:
        require(source is None, "leak")
    trials = []
    for method in order(mode, ranking, recipe):
        trials.append(method)
        plan = propose(choices(task.task), method)
        if -1 not in plan:
            break
    run = Run(signed, signed.fingerprint(), origin, mode, ranking, start,
              tuple(trials), plan, "pending", ())
    if run.decision > task.deadline:
        return replace(run, status="too_late")
    if not acceptable(task.task, plan):
        return replace(run, status="rejected")
    ledger = ((task.key, task.client, -worker.ask), (task.key, worker.who, worker.ask))
    return replace(run, status="paid", transfers=ledger)


def validate(run: Run, source=None):
    """Reconstruct the complete signed path before totals, including failures."""
    same = play(run.signed, run.start, run.ranking, run.mode, source)
    require(same == run, "receipt mismatch")


def assess(runs, sources=None):
    """One 28-day window, one worker and family. Include costs of failed bids won."""
    if not runs:
        return False
    worker = runs[0].signed.chosen.who
    family = runs[0].signed.need.task.family
    keys = set()
    last = -1
    paid = []
    net = 0
    for result in runs:
        x = result.signed
        validate(result, (sources or {}).get(x.need.key))
        require(x.chosen.who == worker and x.need.task.family == family
                and x.need.key not in keys and last < x.need.at and result.decision < 28 * DAY,
                "duplicate, overlapping or wrong job")
        keys.add(x.need.key)
        last = result.decision
        net += result.net
        if result.status == "paid":
            paid.append(result)
    days = {r.decision // DAY for r in paid}
    clients = {r.signed.need.client for r in paid}
    return (len(days) >= 3 and len(clients) >= 2 and len(paid) > len(clients)
            and min(days) < 14 <= max(days) and net > 0)
