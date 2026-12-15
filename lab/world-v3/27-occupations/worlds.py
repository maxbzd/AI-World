"""Synthetic paired markets. Demand, consent, practice and outcomes are lab-only."""
from collections import Counter
from dataclasses import dataclass, field, replace
from hashlib import blake2b

from evidence import Evidence, Expected, Observed, RunKey, validates
from ledger import DAY, Book, replay, require
from practice import (LESSON_COST, Lesson, Method, Work, Worker,
                      profile, scheduled)

DAYS = 28
EXIT = 14
TEACHER, STUDENT, PEER = 1, 2, 3
WORKERS = (TEACHER, STUDENT, PEER)
BUYERS = (11, 12, 13, 14, 15)
INITIAL = {i: 0 for i in WORKERS} | {i: 250_037 for i in BUYERS}


def draw(seed, day, key, limit=100):
    """An intervention never shifts the random stream for a later choice."""
    h = blake2b(f"27:{seed}:{day}:{key}".encode(), digest_size=8).digest()
    return int.from_bytes(h, "big") % limit


@dataclass(frozen=True)
class Request:
    buyer: int
    work: Work
    offer: int
    limit: int
    willing: bool

    samples: tuple[tuple[int, int], ...]

    def accepts(self, output, marks, operations):
        """Buyer checks completeness, operation coverage and order, not a caption."""
        return validates(self.work, self.samples, output, marks, operations)

    def choose(self, quotes, cash):
        if not self.willing or self.offer > self.limit or cash < self.offer * 100:
            return None
        # Pick by an independent preference, then a stable ID. Can reject a counter later.
        return min(quotes, default=None)

    def agrees(self, fee, cash):
        return self.willing and fee <= self.limit and 100 * fee <= cash


@dataclass
class Market:
    seed: int
    method: Method
    people: dict
    target: Work | None = None
    access: bool = True
    pricing: str = "history"
    book: Book = field(default_factory=lambda: Book(INITIAL))
    journal: list = field(default_factory=list)
    evidence: Evidence = field(init=False)
    families: dict = field(default_factory=dict)  # evaluation only
    decisions: list = field(default_factory=list)
    lesson: Lesson | None = None
    teaching_time: Counter = field(default_factory=Counter)
    other: Counter = field(default_factory=Counter)

    def __post_init__(self):
        self.evidence = Evidence(RunKey(self.seed, self.target, self.method, self.access, self.pricing))

    def emit(self, actor, op, day, **fields):
        effects = []
        minutes = {"deliver": 64, "pay": 10}.get(op, 4)
        if op == "pay":
            d = self.book.deals[fields["deal"]]
            effects = [[actor, {"type": "cash", "amount": -d.fee * 100}],
                       [d.worker, {"type": "cash", "amount": d.fee * 100}]]
        action = {"primitive": {"kind": "society", "op": op, **fields},
                  "ok": True, "note": "", "minutes": minutes, "effects": effects,
                  "price": None}
        seq = len(self.journal) + 1
        row = {"seq": seq, "at": day * DAY,
               "event": {"type": "action_resolved", "id": actor,
                         "intent": "lab27", "actions": [action]}}
        self.book.apply(row)
        self.journal.append(row)
        return seq

    def busy(self, who, day):
        return (self.book.used[who, day] + self.teaching_time[who, day]
                + self.other[who, day])

    def history(self, who, work, day):
        return profile(self.book, self.evidence.paid_work, who, work,
                       self.method, day, len(self.journal))

    def teach(self, day, wants):
        if self.lesson or day >= EXIT or not self.access:
            return
        # Public portfolio of the first resident. Only a real observed example
        # can anchor a lesson; the learner never sees a future request.
        portfolio = []
        for p in self.book.paid:
            if p.contract.worker != TEACHER:
                continue
            observed = self.evidence.paid_work(p)
            if observed is not None:
                h = self.history(TEACHER, observed, day)
                if h.stable and p.seq in h.sources:
                    portfolio.append((len(h.sources), p.seq, h))
        for _, _, source in sorted(portfolio, reverse=True):
            self.lesson = self.people[STUDENT].study(
                day, self.busy(STUDENT, day), source, len(self.journal),
                access=self.access, wants=wants,
            )
            if self.lesson:
                self.teaching_time[STUDENT, day] += LESSON_COST
                return

    def trade(self, day, req, order):
        quotes = []
        history = {}
        for who in order:
            if who == TEACHER and day >= EXIT:
                continue
            worker = self.people[who]
            h = history[who] = self.history(who, req.work, day)
            bid = worker.bid(day, self.busy(who, day), h, self.lesson, pricing=self.pricing)
            if bid is not None:
                # Buyer-specific cost of inconvenience; excludes unknown contacts.
                distance = draw(self.seed, day, f"distance:{who}", 60)
                if distance < 55:
                    quotes.append((bid + distance, who, bid))
        b = req.buyer
        choice = req.choose(quotes, self.book.cash[b])
        record = {"day": day, "buyer": b, "result": "no match"}
        self.decisions.append(record)
        if not choice:
            return
        _, w, bid = choice
        key = len(self.book.deals) + 1
        record.update(worker=w, deal=key, sources=history[w].sources,
                      stable=history[w].stable, bid=bid)
        # One request per day. No open contracts carried over between rounds.
        offered = self.emit(b, "offer", day, to=w, brief=req.work.need, fee=req.offer, days=2)
        self.evidence.expect(Expected(self.evidence.scope, key, offered, b, w,
                                      req.work, req.samples))
        if bid > req.offer:
            self.emit(w, "counter", day, deal=key, fee=bid, days=2)
            if not req.agrees(bid, self.book.cash[b]):
                self.emit(b, "cancel", day, deal=key)
                record.update(result="too expensive")
                return
            self.emit(b, "accept", day, deal=key)
        else:
            self.emit(w, "accept", day, deal=key)
        # Small tangible payload common to all stimuli: put every measured
        # point in order. A dropout can leave one point unobserved. Labels are
        # instrumented metadata; this is not an audio or map renderer.
        signal = draw(self.seed, day, f"quality:{w}")
        for attempt in (1, 2):
            missing = signal < (20 if attempt == 1 else 8)
            observed = req.samples[1:] if missing else req.samples
            marks = tuple(sorted(observed))
            steps = req.work.operations if marks else frozenset()
            output = req.work.result
            delivery = self.emit(w, "deliver", day, deal=key,
                                 text=f"{key}/{attempt} {output} {marks}")
            if req.accepts(output, marks, steps):
                # External inspection is a simulated observation, not inferred
                # from the brief or submission. Some receipts lack telemetry.
                if draw(self.seed, day, "sensor") >= 5:
                    self.evidence.observe(Observed(
                        self.evidence.scope, key, w, delivery, day * DAY,
                        len(self.journal), output, steps, marks,
                    ))
                payment = self.emit(b, "pay", day, deal=key)
                record.update(result="paid", delivery=delivery, pay=payment)
                return
            if attempt == 1:
                self.emit(b, "revise", day, deal=key, feedback="Повторить замер")
        self.emit(w, "cancel", day, deal=key)
        record.update(result="failed")

    def audit(self):
        # Independent fold of cash deltas, not of profile totals or quotes.
        cash = INITIAL.copy()
        for row in self.journal:
            for action in row["event"]["actions"]:
                if action["ok"]:
                    for who, effect in action["effects"]:
                        if effect["type"] == "cash":
                            cash[who] += effect["amount"]
        again = replay(reversed(self.journal), INITIAL)
        require(cash == self.book.cash == again.cash and sum(cash.values()) == sum(INITIAL.values()),
                "cash mismatch")
        require(again.paid == self.book.paid and again.used == self.book.used, "replay mismatch")
        for w in WORKERS:
            income = sum(p.contract.fee * 100 for p in again.paid if p.contract.worker == w)
            require(cash[w] == income, "unearned wage")
            for day in range(DAYS):
                require(self.busy(w, day) + scheduled(self.people[w].schedule, day) <= 720,
                        "double use of minutes")


def run(seed, target, method=Method(), *, access=True, rename=False, order=WORKERS,
        pricing="history"):
    # Different work can have exactly the same title and result as the target.
    alias = "مُرمّم الصوت" if rename else "Мастер"
    extra = "editing"
    people = {
        TEACHER: Worker(1, alias, target.skills | {extra}, "freelance", 125),
        STUDENT: Worker(2, "Нова практика", frozenset({"navigation"}),
                        "part_time", 115, may_work=draw(seed, 0, "right") >= 5),
        PEER: Worker(3, alias, target.skills | {extra}, "shifts", 145),
    }
    market = Market(seed, method, people, target=target, access=access, pricing=pricing)
    wants = draw(seed, 0, "wants") >= 12
    demand = 42 + draw(seed, 0, "mix", 45)
    collapse = draw(seed, 0, "collapse") < 12
    for day in range(DAYS):
        for worker in WORKERS:
            slack = 720 - scheduled(people[worker].schedule, day)
            market.other[worker, day] = draw(seed, day, f"busy:{worker}", slack + 1)
        market.teach(day, wants)
        mix = draw(seed, day, "family")
        if mix < demand and not (collapse and day >= EXIT):
            family = "target"
            work = replace(target,
                           result=target.result if draw(seed, day, "format") < 68 else "index",
                           audience=target.audience if draw(seed, day, "audience") < 74 else "visitor")
        elif mix % 3:
            family = "archive"
            work = Work("preserve", target.result, frozenset({"restore", "clean"}),
                        frozenset({extra}), "archive")
        else:
            family = "errand"
            work = Work("deliver", "receipt", frozenset({"route", "carry"}),
                        frozenset({"navigation"}), "resident")
        req = Request(BUYERS[draw(seed, day, "buyer", len(BUYERS))], work,
                      105 + draw(seed, day, "offer", 60),
                      140 + draw(seed, day, "budget", 80), draw(seed, day, "buy") >= 7,
                      tuple((draw(seed, day, f"position:{i}"), i) for i in range(4)))
        market.trade(day, req, order)
        if "deal" in market.decisions[-1]:
            market.families[market.decisions[-1]["deal"]] = family
    market.audit()
    return market
