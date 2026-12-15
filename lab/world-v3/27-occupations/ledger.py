"""Cash-only projection of a complete, ordered society deal stream.

Events are trusted judge decisions, not requests; economic contradictions stop replay.
The envelope (seq, at, event) preserves the original event number and SimTime.
"""
from collections import Counter
from dataclasses import dataclass, replace
import json

DAY = 1440
OPS = {"offer", "counter", "accept", "deliver", "revise", "pay", "cancel"}


def require(condition, why):
    if not condition:
        raise ValueError(why)


def number(value, low=1, high=2**32 - 1):
    require(type(value) is int and low <= value <= high, f"invalid number: {value}")
    return value


@dataclass(frozen=True)
class Deal:
    buyer: int
    worker: int
    author: int
    fee: int
    days: int
    due: int
    offered: int
    offers: int = 1
    phase: str = "offered"
    accepted: int | None = None
    delivery: int | None = None
    delivered_at: int | None = None
    result: str = ""
    revised: bool = False
    minutes: int = 0

    def open(self, at):
        return self.phase in ("working", "delivered") or (
            self.phase == "offered" and at < self.due
        )


@dataclass(frozen=True)
class Payment:
    seq: int
    at: int
    deal: int
    contract: Deal


class Book:
    def __init__(self, initial):
        self.cash = dict(initial)
        self.deals = {}
        self.paid = []
        self.used = Counter()
        self.seen = {}

    def apply(self, row):
        seq, at, event = number(row["seq"]), row["at"], row["event"]
        require(type(at) is int, "SimTime must be integer minutes")
        fingerprint = json.dumps(row, sort_keys=True, allow_nan=False)
        if seq in self.seen:
            require(self.seen[seq] == fingerprint, "conflicting event IDs")
            return
        require(not self.seen or seq > next(reversed(self.seen)), "out of order")
        require(event["type"] == "action_resolved", "expected ActionResolved")
        accepted = []
        for action in event["actions"]:
            p = action["primitive"]
            if p["kind"] == "society" and p["op"] in OPS:
                require(type(action["ok"]) is bool, "ok must be boolean")
                if action["ok"]:
                    accepted.append(action)
        require(len(accepted) <= 1, "multiple accepted deal steps in one intent")
        if accepted:
            self._advance(seq, at, number(event["id"]), accepted[0])
        self.seen[seq] = fingerprint

    def _advance(self, seq, at, who, action):
        p = action["primitive"]
        op = p["op"]
        minutes = number(action["minutes"], high=DAY)
        cash = [(number(i), number(d["amount"], -(2**63), 2**63 - 1))
                for i, d in action["effects"] if d["type"] == "cash"]
        require(op == "pay" or not cash, "unexpected cash")
        if op in ("offer", "counter"):
            fee, days = number(p["fee"], high=100_000), number(p["days"], high=90)
        if op == "offer":
            key = len(self.deals) + 1  # Society::record, not an ID inferred from text
            other = number(p["to"])
            require(other != who and other in self.cash and self.cash[who] >= fee * 100,
                    "invalid parties or budget")
            active = [d for d in self.deals.values() if d.open(at)]
            for party in (who, other):
                require(sum(party in (d.buyer, d.worker) for d in active) < 3,
                        "open contract limit")
            require(all({d.worker, d.buyer} != {who, other} for d in active),
                    "second open contract for this pair")
            deal = Deal(who, other, who, fee, days, at + 14 * DAY, offered=seq)
        else:
            key = number(p["deal"])
            d = self.deals.get(key)
            require(d and d.open(at) and who in (d.buyer, d.worker), "not a party or closed")
            buyer = who == d.buyer
            if op in ("counter", "accept"):
                require(d.phase == "offered" and d.author != who, "not your turn")
            if op == "counter":
                require(d.offers < 5 and (fee, days) != (d.fee, d.days), "invalid counter")
                require(not buyer or self.cash[who] >= 100 * fee, "counter over budget")
                deal = replace(d, fee=fee, days=days, author=who,
                               offers=d.offers + 1, due=at + 14 * DAY)
            elif op == "accept":
                require(self.cash[d.buyer] >= 100 * d.fee, "accept over budget")
                deal = replace(d, phase="working", accepted=seq, due=at + d.days * DAY)
            elif op == "deliver":
                result = p["text"].strip()
                require(not buyer and d.phase == "working" and result and result != d.result
                        and minutes >= 60, "bad delivery")
                deal = replace(d, phase="delivered", delivery=seq, delivered_at=at,
                               result=result, due=at + 7 * DAY)
            elif op == "revise":
                require(buyer and d.phase == "delivered" and not d.revised, "bad revision")
                deal = replace(d, phase="working", revised=True, due=at + d.days * DAY)
            elif op == "cancel":
                require(not buyer or d.phase == "offered"
                        or (d.phase == "working" and at >= d.due), "bad cancellation")
                deal = replace(d, phase="cancelled")
            else:  # pay
                amount = d.fee * 100
                require(buyer and d.phase == "delivered" and self.cash[who] >= amount,
                        "payment without funded delivery")
                require(sorted(cash) == sorted([(who, -amount), (d.worker, amount)]),
                        "cash effects differ from last terms")
                deal = replace(d, phase="paid")
                for actor, change in cash:
                    self.cash[actor] += change
                self.paid.append(Payment(seq, at, key, deal))
        if who == deal.worker:
            deal = replace(deal, minutes=deal.minutes + minutes)
        self.deals[key] = deal
        self.used[who, at // DAY] += minutes


def replay(rows, initial, through=None):
    book = Book(initial)
    for row in sorted(rows, key=lambda x: x["seq"]):
        if through is None or row["seq"] <= through:
            book.apply(row)
    return book
