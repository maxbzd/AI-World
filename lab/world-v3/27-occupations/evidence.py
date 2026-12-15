"""Keep trusted request, observed delivery and settled money separate.

These checks establish agreement between two sidecars and the event log. An
instrumented result is evidence only in its own run; this is not authentication.
"""
from collections import Counter
from dataclasses import dataclass, field
from enum import StrEnum
from itertools import pairwise

from ledger import Deal, Payment, require
from practice import Method, Work

Marks = tuple[tuple[int, int], ...]


def marks_valid(payload):
    return type(payload) is tuple and bool(payload) and all(
        type(point) is tuple and len(point) == 2 and all(type(x) is int for x in point)
        for point in payload
    )


def validates(work, expected, result, marks, operations):
    """A label is not a result: inspect completeness, order and operations."""
    return (result == work.result and operations == work.operations
            and marks_valid(marks) and marks_valid(expected) and Counter(marks) == Counter(expected)
            and all(a <= b for a, b in pairwise(marks)))


@dataclass(frozen=True)
class RunKey:
    seed: int
    stimulus: Work | None
    method: Method
    access: bool
    pricing: str


@dataclass(frozen=True)
class Expected:
    scope: RunKey
    deal: int
    offered: int
    buyer: int
    worker: int
    work: Work
    samples: Marks


@dataclass(frozen=True)
class Observed:
    scope: RunKey
    deal: int
    worker: int
    delivery: int
    at: int
    after_seq: int   # cursor when the sidecar was received, not when the work was planned
    result: str
    operations: frozenset[str]
    marks: Marks


class Verdict(StrEnum):
    UNSEEN = "unseen"
    CONFLICT = "conflict"
    WITNESSED = "witnessed"


@dataclass
class Evidence:
    scope: RunKey
    expected: dict[int, Expected] = field(default_factory=dict)
    observed: dict[int, Observed] = field(default_factory=dict)

    def expect(self, spec: Expected):
        require(spec.scope == self.scope, "foreign offer")
        prior = self.expected.setdefault(spec.deal, spec)
        require(prior == spec, "conflicting expectations")

    def observe(self, witness: Observed):
        require(witness.scope == self.scope, "foreign observation")
        prior = self.observed.setdefault(witness.delivery, witness)
        require(prior == witness, "conflicting observation")

    def operation(self, id_: int, d: Deal, *, at: int, through: int) -> Verdict:
        """A fact about the latest delivery, not a finding of specialization.

        A reader at `through` cannot distinguish later information from absent
        information. Use a corresponding prefix of the ledger for live views.
        """
        e = self.expected.get(id_)
        o = self.observed.get(d.delivery)
        if not e or not o or d.delivery is None or d.delivery > through:
            return Verdict.UNSEEN
        if any(type(x) is not int for x in (
                e.deal, e.offered, e.buyer, e.worker, o.deal, o.worker,
                o.delivery, o.at, o.after_seq)):
            return Verdict.CONFLICT
        if o.after_seq > through or o.at > at:
            return Verdict.UNSEEN
        if (e.scope != self.scope or o.scope != self.scope
                or e.deal != id_ or o.deal != id_ or e.offered != d.offered
                or e.buyer != d.buyer or e.worker != d.worker or o.worker != d.worker
                or o.delivery != d.delivery
                or not 0 < e.offered < d.delivery <= o.after_seq
                or d.delivered_at is None or not d.delivered_at <= o.at
                or not validates(e.work, e.samples, o.result, o.marks, o.operations)):
            return Verdict.CONFLICT
        return Verdict.WITNESSED

    def paid_status(self, payment: Payment) -> Verdict:
        """Reconstructed at settlement. Late evidence never rewrites training."""
        return self.operation(payment.deal, payment.contract,
                              at=payment.at, through=payment.seq - 1)

    def paid_work(self, payment: Payment) -> Work | None:
        if self.paid_status(payment) == Verdict.WITNESSED:
            return self.expected[payment.deal].work
        return None
