"""Replay the ordered game journal, not a market inferred from title similarity."""
from __future__ import annotations

import argparse
import hashlib
from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import dataclass
import json
import math
import re
from pathlib import Path

from trace56 import DAYS, END, PILOT, SEEDS, Death, Point, Step, play, require

DAY = 1440
MIN_WORLDS, MIN_FAMILIES = 4, 2
INTERVIEW = "Составить три вопроса для интервью с новым жителем района."
FAMILIES = {
    "care": "mechanics repair craft cleaning sewing construction",
    "city": "transport driving logistics navigation urban service",
    "creative": "journalism writing photo story music acting design video",
}
FIELD = {field: name for name, fields in FAMILIES.items() for field in fields.split()}
ORDER_OPS = {"offer", "counter", "accept", "deliver", "revise", "pay", "cancel"}


@dataclass
class Deal:
    id: int
    buyer: int
    worker: int
    brief: str
    family: str
    fee: int
    days: int
    proposer: int
    offer: Point
    due: int
    phase: str = "offered"
    accepted: Point | None = None
    first_delivery: Point | None = None
    delivered: Point | None = None
    paid: Point | None = None
    cancelled: Point | None = None
    revised: Point | None = None
    buyer_min: int = 0
    worker_min: int = 0
    counters: int = 0
    late: bool = False
    paid_late: bool = False
    plan: str = ""

    def move(self, row: Step):
        p, at, who = row.p, row.point, row.who
        op = p["op"]
        require(who in (self.worker, self.buyer), "foreign actor")
        require(self.phase not in {"paid", "cancelled", "bereaved"}, "closed order")
        if self.phase == "offered":
            require(at.minute < self.due, "expired offer")
        if op in {"offer", "counter"}:
            require(1 <= p["fee"] <= 100000 and 1 <= p["days"] <= 90, "bad terms")
        if op != "pay":
            peer = self.buyer if who == self.worker else self.worker
            messages = [(i, e["to"], e["text"]) for i, e in row.effects
                        if e["type"] == "message"]
            require(not row.cash and len(messages) == 1
                    and messages[0][:2] == (who, peer), "missing mail or early payment")
            text = messages[0][2]
            match = re.search(r"№(\d+)", text)
            require(match and match[1] == str(self.id), "wrong message id")
            if op in {"offer", "counter", "accept"}:
                require(f' {p.get("fee", self.fee)} ₴' in text
                        and f' {p.get("days", self.days)} дн.' in text, "terms mismatch")
        minutes = row.action["minutes"]
        require(minutes > 0, "unpriced time")
        if who == self.worker:
            self.worker_min += minutes
        else:
            self.buyer_min += minutes
        if op == "offer":
            require(who != self.worker and text.endswith(" " + self.brief), "bad brief")
        elif op in ("accept", "counter"):
            require(self.phase == "offered" and who != self.proposer, "no consent")
            if op == "counter":
                require(self.counters < 4 and (p["fee"], p["days"]) != (self.fee, self.days),
                        "invalid counter")
                self.proposer = who
                self.fee, self.days = p["fee"], p["days"]
                self.counters += 1
                self.due = at.minute + 14 * DAY
            else:
                self.accepted = at
                self.phase = "working"
                self.due = at.minute + self.days * DAY
        elif op == "deliver":
            require(self.phase == "working" and who == self.worker
                    and p["text"].strip() and text.endswith(" " + p["text"])
                    and minutes >= 60, "invalid delivery")
            self.late |= at.minute >= self.due
            self.plan = hashlib.sha256(p["text"].encode()).hexdigest()
            self.first_delivery = self.first_delivery or at
            self.delivered, self.phase = at, "delivered"
            self.due = at.minute + 7 * DAY
        elif op == "revise":
            require(self.phase == "delivered" and who == self.buyer
                    and self.revised is None, "invalid revision")
            self.revised, self.phase = at, "working"
            self.due = at.minute + self.days * DAY
        elif op == "pay":
            require(self.phase == "delivered" and who == self.buyer, "invalid decision")
            amount = self.fee * 100
            require(amount > 0 and minutes == 10
                    and row.cash == sorted([(self.buyer, -amount), (self.worker, amount)]),
                    "payment mismatch")
            self.paid_late = at.minute >= self.due
            self.paid, self.phase = at, "paid"
        elif op == "cancel":
            require(who == self.worker or self.phase == "offered"
                    or (self.phase == "working" and at.minute >= self.due), "invalid cancellation")
            self.cancelled, self.phase = at, "cancelled"
        else:
            raise ValueError(op)


def is_repeat(first, job):
    return (first.paid is not None and first.paid.before(job.offer) and first.brief == job.brief
            and (first.buyer, first.worker, first.family) == (job.buyer, job.worker, job.family))


def economic_windows(paid):
    """Count unique worker/family profiles, not all overlapping windows."""
    groups = defaultdict(list)
    for job in paid:
        groups[job.worker, job.family].append(job)
    count = 0
    for group in groups.values():
        for first_day in range(DAYS - 28 + 1):
            window = [j for j in group if first_day <= j.paid.minute // DAY < first_day + 28]
            days = {j.paid.minute // DAY - first_day for j in window}
            if (len(days) >= 3 and len({j.buyer for j in window}) >= 2
                    and min(days) < 14 <= max(days)
                    and any(is_repeat(a, b) for a in window for b in window)):
                count += 1
                break
    return count


class Audit:
    def __init__(self):
        self.count = Counter()
        self.deals = {}
        self.cards = {}
        self.created = {}
        self.uses = set()
        self.deceased = set()
        self.examples = {}

    def close(self, step):
        require(step.who not in self.deceased, "duplicate death")
        self.deceased.add(step.who)
        self.count["deaths"] += 1
        for job in self.deals.values():
            if (step.who in (job.worker, job.buyer) and not job.paid and not job.cancelled
                    and (job.phase != "offered" or step.point.minute < job.due)):
                job.phase, job.cancelled = "bereaved", step.point
        for card in self.cards.values():
            if (step.who in (card["owner"], card["partner"])
                    and card["stage"] not in {"published", "stopped"}):
                card["stage"] = "stopped"

    def order(self, step):
        p, who, at = step.p, step.who, step.point
        op = p["op"]
        if not step.action["ok"]:
            require(not step.cash, "failed payment moved money")
            self.count["rejected_" + op] += 1
            return
        if op == "offer":
            require(p["brief"] == INTERVIEW, "unclassified offer: review required")
            key = len(self.deals) + 1
            job = Deal(key, who, p["to"], p["brief"], "creative", p["fee"], p["days"],
                       who, at, at.minute + 14 * DAY)
            self.deals[key] = job
            prior = [card for i, card in self.cards.items()
                     if card["owner"] == who and self.created[i].before(at)]
            self.count["offer_after_topic"] += any(FIELD.get(c["field"]) == job.family
                                                   for c in prior)
            self.count["offer_linked_need"] += any(c["need"].strip() == job.brief.strip()
                                                   for c in prior)
        else:
            job = self.deals[p["deal"]]
        job.move(step)
        self.count[op] += 1
        if op == "cancel":
            self.count["cancel_by_client" if who == job.buyer else "cancel_by_worker"] += 1
        if op == "pay":
            self.examples.setdefault("paid", dict(
                order=job.id, buyer=job.buyer, worker=job.worker,
                seq=[j.seq for j in (job.offer, job.accepted, job.delivered, job.paid)],
                fee_minor=job.fee*100))

    def idea(self, step):
        who, p, at = step.who, step.p["action"], step.point
        records = [(i, e["record"]) for i, e in step.effects if e["type"] == "initiative"]
        if not step.action["ok"]:
            require(not records, "rejected idea persisted")
            return
        require(len(records) == 1 and records[0][0] == who, "bad initiative receipt")
        record = records[0][1]
        if p["op"] == "adopt":
            key = p["id"]
            source = self.cards[key]
            authors = [i for i in (source["owner"], source["partner"]) if i is not None]
            fee = 100 * source["fee_uah"]
            cash = [(who, -fee)] + [(i, fee // len(authors)) for i in authors]
            require(source["stage"] == "published" and who not in authors
                    and (who, key) not in self.uses and record == {"Use": {"id": key}}
                    and step.action["minutes"] == 60
                    and step.cash == (sorted(cash) if fee else []), "bad adoption")
            lessons = [(i, e["record"]["entry"]) for i, e in step.effects
                       if e["type"] == "life" and e["record"]["change"] == "session"]
            require(len(lessons) == 1 and lessons[0][0] == who, "experience missing")
            entry = lessons[0][1]
            change = entry["change"]
            require(entry["at"] == at.minute and entry["subject"] == source["field"]
                    and entry["activity"] == "experience" and entry["minutes"] == 60
                    and math.isfinite(change), "wrong experience")
            require(who not in self.deceased and (not fee or not self.deceased.intersection(authors)),
                    "inactive party to use")
            self.count["use_no_gain"] += change <= 0
            self.count["paid_use_no_gain"] += change <= 0 and fee > 0
            self.uses.add((who, key))
            self.count["uses"] += 1
            self.count["paid_uses"] += fee > 0
            self.count["use_fees_minor"] += fee
            # Count one Use per observation; alternative ideas are not replicates.
            own = [i for i, c in self.cards.items() if c["owner"] == who
                   and c["stage"] not in {"stopped", "published"}
                   and self.created[i].before(at)]
            old = [i for i in own if self.created[i].before(self.created[key])]
            other = [i for i in old if FIELD.get(source["field"])
                     and FIELD.get(self.cards[i]["field"])
                     and FIELD[source["field"]] != FIELD[self.cards[i]["field"]]
                     and self.cards[i]["need"] != source["need"]]
            self.count["own_active_at_use"] += bool(own)
            self.count["own_before_source"] += bool(old)
            self.count["different_topic"] += bool(other)
            if other:
                self.examples.setdefault("different_topic", dict(
                    actor=who, author=source["owner"], own=other[0], source=key,
                    source_field_change=change, fee_minor=fee,
                    seq=[self.created[other[0]].seq, self.created[key].seq, at.seq]))
            return

        card = record["Save"]["card"]
        i = card["id"]
        if p["op"] == "propose":
            require(i not in self.cards and who == card["owner"]
                    and at.minute == card["created"] and p["need"] == card["need"] and p["field"] == card["field"],
                    "bad proposal")
            self.created[i] = at
            self.count["proposals"] += 1
        else:
            require(i in self.cards and p["id"] == i and
                    all(card[k] == self.cards[i][k] for k in ("owner", "created", "field", "need")),
                    "unknown or changed initiative")
        self.cards[i] = card.copy()

    def end(self):
        c = self.count.copy()
        examples = deepcopy(self.examples)
        for name in (*ORDER_OPS, "active_job", "buyer_ever_worker", "buyer_then_worker",
                     "client_min", "worker_min", "clock_consistent", "receipts_minor",
                     "offer_after_topic", "offer_linked_need", "preexisting_job", "third_party",
                     "unpaid_worker_min", "uses", "paid_uses", "use_fees_minor",
                     "own_active_at_use", "own_before_source", "proposals",
                     "use_no_gain", "paid_use_no_gain", "paid_late_delivery", "paid_late_review",
                     "paid_within_both", "repeat_same_text", "deaths", "unpaid_offered", "unpaid_expired", "unpaid_working",
                     "unpaid_cancelled", "unpaid_delivered", "unpaid_bereaved", "repeat_offer",
                     "repeat_paid", "cancel_by_client", "cancel_by_worker", "different_job",
                     "different_topic", "attempted", "client_decision", "delivered_unpaid"):
            c[name] += 0
        for family in (*FAMILIES, "other"):
            for name in ("problem", "solo", "stopped"):
                c[f"{name}_{family}"] += 0
        for card in self.cards.values():
            family = FIELD.get(card["field"], "other")
            c["problem_" + family] += 1
            if card["stage"] == "published" and card["partner"] is None and card["owner_work"]:
                c["solo_" + family] += 1
            if card["stage"] == "stopped":
                c["stopped_" + family] += 1

        jobs = list(self.deals.values())
        paid = [j for j in jobs if j.paid]
        for job in jobs:
            c["paid_late_delivery"] += bool(job.paid and job.late)
            c["paid_late_review"] += bool(job.paid and job.paid_late)
            c["paid_within_both"] += bool(job.paid and not (job.late or job.paid_late))
            c["client_min"] += job.buyer_min
            c["worker_min"] += job.worker_min
            c["unpaid_worker_min"] += job.worker_min if not job.paid else 0
            c["receipts_minor"] += job.fee * 100 if job.paid else 0
            c["attempted"] += bool(job.delivered)
            c["client_decision"] += bool(job.paid or job.revised)
            c["delivered_unpaid"] += bool(job.delivered and not job.paid)
            if not job.paid:
                phase = "expired" if job.phase == "offered" and END >= job.due else job.phase
                c["unpaid_" + phase] += 1
                examples.setdefault("unpaid", dict(order=job.id, seq=job.offer.seq, phase=phase))
            if any(is_repeat(a, job) for a in paid):
                c["repeat_offer"] += 1
                c["repeat_paid"] += bool(job.paid)
                c["repeat_same_text"] += bool(job.paid and any(
                    is_repeat(a, job) and a.plan == job.plan for a in paid))
                examples.setdefault("repeat", dict(order=job.id, seq=job.offer.seq))
        c["economic_proxy"] = economic_windows(paid)
        # A fulfilled for B; B already has a distinct job for C or has no such goal.
        # Only pre-contact evidence may qualify; B's future success is irrelevant.
        families = set()
        for source in paid:
            ordered = (source.offer.before(source.accepted)
                       and source.accepted.before(source.delivered)
                       and source.delivered.before(source.paid))
            c["clock_consistent"] += ordered
            targets = [j for j in jobs if j.worker == source.buyer and j.accepted]
            c["buyer_ever_worker"] += bool(targets)
            c["buyer_then_worker"] += any(source.paid.before(j.offer) for j in targets)
            targets = [j for j in targets if j.buyer != source.worker]
            c["third_party"] += bool(targets)
            old = [j for j in targets if j.accepted.before(source.offer)]
            c["preexisting_job"] += bool(old)
            if old:
                examples.setdefault("prior", []).append(dict(
                    source=source.id, target=[j.id for j in old],
                    target_accepted=[j.accepted.seq for j in old],
                    first_delivery=[j.first_delivery.seq if j.first_delivery else None for j in old],
                    target_due=[j.accepted.minute + j.days * DAY for j in old],
                    source_offer=source.offer.seq, source_paid=source.paid.seq,
                    paid_minute=source.paid.minute))

            active = [j for j in old if ordered and j.offer.before(j.accepted)
                      and source.paid.minute < j.accepted.minute + j.days * DAY
                      and all(not x or source.paid.before(x) for x in (j.first_delivery, j.cancelled))]
            c["active_job"] += bool(active)
            distinct = [j for j in active if j.family != source.family]
            c["different_job"] += bool(distinct)
            families.update(j.family for j in distinct)
        return dict(count=dict(c), examples=examples, candidate_families=sorted(families),
                    paid_text_hashes=sorted({j.plan for j in paid}))


def audit(steps):
    a = Audit()
    for row in steps:
        if isinstance(row, Death):
            a.close(row)
            continue
        p = row.p
        if p["kind"] == "society":
            require(p["op"] != "commission", "non-default evening order")
            if p["op"] in ORDER_OPS:
                a.order(row)
        elif p["kind"] == "initiative":
            a.idea(row)
    return a.end()


def series(exe, seeds):
    rows = []
    for seed in seeds:
        summary, steps = play(exe, seed)
        rows.append({**summary, **audit(steps)})
    require(len({r["roster"] for r in rows}) == len(rows), "duplicate world")
    return rows


def totals(rows):
    c = Counter()
    for row in rows:
        c.update(row["count"])
    c["distinct_paid_texts"] = len({h for row in rows for h in row["paid_text_hashes"]})
    c["worlds_different_job"] = sum(r["count"]["different_job"] > 0 for r in rows)
    c["candidate_families"] = len({k for r in rows for k in r["candidate_families"]})
    # Screening is a necessary condition only. Before any effect estimate,
    # inspect provenance and use of the specific operation (never infer from a title).
    c["screening_min_met"] = (c["worlds_different_job"] >= MIN_WORLDS
                              and c["candidate_families"] >= MIN_FAMILIES)
    return dict(sorted(c.items()))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("exe", type=Path)
    parser.add_argument("--pilot", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--record", type=Path)
    mode.add_argument("--verify", type=Path)
    args = parser.parse_args()
    rows = series(args.exe, [PILOT] if args.pilot else SEEDS)
    data = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows)
    if args.record:
        with args.record.open("x", encoding="utf8") as f:
            f.write(data)
    if args.verify:
        require(args.verify.read_text(encoding="utf8") == data, "results differ")
    print(json.dumps(totals(rows), indent=2))
    print(f"{len(rows)} worlds, {sum(x['events'] for x in rows)} events, "
          f"{sum(x['primitives'] for x in rows)} primitives")


if __name__ == "__main__":
    main()
