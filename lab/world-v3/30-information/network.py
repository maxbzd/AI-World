"""Synthetic fixture. Only Read and Observation cross the boundary into local.py."""

from dataclasses import dataclass, replace
from hashlib import sha256
from random import Random

from local import Client, History, Question, Read, Version, may_relay

START = 540  # SimTime: minutes since 2019-01-01 00:00
EARLY, UPDATE, LATE, END = (START + x for x in (20, 30, 60, 80))
SHOP = Question(17, START, END + 1)
LISTENERS = tuple(range(100, 116))


@dataclass(frozen=True)
class Fact:
    uid: str
    question: Question
    at: int
    opened: bool | None


def status(facts, question, now):
    if not question.active(now):
        return None
    before = [f for f in facts if f.question == question and f.at <= now]
    if not before:
        return None
    latest = max(f.at for f in before)
    values = {f.opened for f in before if f.at == latest}
    if len(values) != 1:
        raise ValueError("conflicting facts")
    return values.pop()


def grade(facts, claim, now):
    if now < claim.issued:
        return "unknown"
    then = status(facts, claim.question, claim.issued)
    current = status(facts, claim.question, now)
    if then is None or current is None:
        return "unknown"
    if then != claim.opened:
        return "error"
    return "stale" if current != then else "correct"


@dataclass(frozen=True)
class Node:
    uid: str
    parent: str | None
    speaker: int
    recipient: int
    at: int
    claim: Version
    state: str

    def as_read(self):
        if self.state != "read":
            raise ValueError("not read")
        return Read(self.uid, self.speaker, self.recipient, self.at, self.claim)


class Trace:
    """One parent pointer per transmission, including dropped and unread copies."""

    def __init__(self):
        self.nodes: dict[str, Node] = {}

    def _insert(self, node: Node):
        if self.nodes.setdefault(node.uid, node) != node:
            raise ValueError("reused node id")

    def publish(self, uid: str, speaker: int, claim: Version):
        self._insert(Node(uid, None, speaker, speaker, claim.issued, claim, "origin"))

    def send(self, parent: str, uid: str, speaker: int, to: int, at: int,
             state: str, *, available: bool = True, attribution: str = "quoted"):
        if state not in ("lost", "mail", "read") or speaker == to:
            raise ValueError("invalid transmission")
        previous = self.nodes[parent]
        if previous.recipient != speaker or previous.at > at:
            raise ValueError("cannot tell someone else's or future story")
        if previous.parent is not None:
            if not may_relay(previous.as_read(), speaker, to, at, available):
                return False
        elif not available:
            return False
        version = previous.claim
        if attribution == "anonymous":
            version = replace(version, author=None, source=None)
        elif attribution == "byline":
            # Relays present their own version, without disclosing who told them.
            version = replace(version, author=speaker, source=speaker)
        elif attribution != "quoted":
            raise ValueError("invalid attribution")
        self._insert(Node(uid, parent, speaker, to, at, version, state))
        return True

    def root(self, uid: str) -> str:
        while (prev := self.nodes[uid].parent) is not None:
            uid = prev
        return uid

    def reads(self, readers, stop):
        grouped = {uid: [] for uid in readers}
        for n in self.nodes.values():
            if n.state == "read" and n.at <= stop and n.recipient in grouped:
                grouped[n.recipient].append(n.as_read())
        return {uid: tuple(sorted(rs, key=lambda r: (r.at, r.uid))) for uid, rs in grouped.items()}


@dataclass(frozen=True)
class World:
    name: str
    clients: tuple[Client, ...]
    facts: tuple[Fact, ...]
    trace: Trace
    potential: frozenset[int]
    disclosure: str


def contacts(rng: Random, clustered: bool) -> dict[int, list[int]]:
    if clustered:
        # Two neighbourhoods with a single bridge for the main bulletin.
        edges = {1: [10, 11, 12, 13, 20], 20: [21], 21: [14, 15, 16, 17]}
    else:
        edges = {1: list(range(10, 18))}
    edges.update({2: [18], 3: [19]})
    for speaker in range(10, 20):
        side = int(speaker in (14, 15, 16, 17, 19))
        audience = LISTENERS[side * 8:side * 8 + 8] if clustered else LISTENERS
        edges[speaker] = [uid for uid in audience if rng.random() < .65]
    return edges


def reachable(edges, starts):
    seen, todo = set(), list(starts)
    while todo:
        src = todo.pop()
        if src not in seen:
            seen.add(src)
            todo.extend(edges.get(src, ()))
    return frozenset(seen.intersection(LISTENERS))


def build(name: str, clustered: bool, *, transport: Trace | None = None) -> World:
    rng = Random(name)
    edges = contacts(rng, clustered)
    disclosure = rng.choice(("quoted", "anonymous", "byline"))
    initial = rng.random() < .5
    later = initial ^ (rng.random() < .20)
    facts = (Fact("F0", SHOP, START, initial),
             Fact("F1", SHOP, START + 25, later),
             # Some outcomes cannot be adjudicated. Calls then return no answer.
             Fact("F2", SHOP, LATE - 1, None if rng.random() < .06 else later))
    reliable = {i: rng.uniform(.55, .92) for i in range(10, 20)}
    clients = []
    for uid in LISTENERS:
        history = tuple(History(i, START - 1, sum(rng.random() < p for _ in range(10)), 10)
                        for i, p in reliable.items())
        clients.append(Client(uid, history, rng.randrange(8), rng.random() < .73))

    trace = Trace() if transport is None else transport

    def propagate(label: str, parent: str):
        before = trace.nodes[parent]
        speaker = before.recipient
        for to in sorted(edges.get(speaker, ())):
            # Contact draws don't move when another route, correction or check vanishes.
            key = f"{name}/{label}/{parent}/{speaker}/{to}"
            uid = sha256(key.encode()).hexdigest()[:24]
            draw = Random(key)
            terminal = to in LISTENERS
            wait = draw.randint(1, 3)
            if label == "correction" and terminal:
                wait += draw.randrange(51)
            at = max(before.at, START + 42 if label == "echo" else START) + wait
            available = draw.random() < (.87 if terminal else .96)
            attempt = draw.random()
            state = "lost" if attempt < .10 else "mail" if attempt < .20 else "read"
            quote = disclosure if terminal and trace.root(parent) in ("first", "fix") else "quoted"
            sent = trace.send(parent, uid, speaker, to, at, state, available=available,
                              attribution=quote)
            if sent and state == "read" and not terminal:
                propagate(label, uid)

    first = initial ^ (rng.random() > .63)
    trace.publish("first", 1, Version(SHOP, START, first, 1, 1))
    propagate("initial", "first")
    for source in (2, 3):
        value = initial ^ (rng.random() > reliable[source + 16])
        key = f"independent-{source}"
        trace.publish(key, source, Version(SHOP, START + 3, value, source, source))
        propagate(key, key)
    if first != later:
        trace.publish("fix", 1, Version(SHOP, UPDATE, later, 1, 1, revision=2))
        propagate("correction", "fix")
    propagate("echo", "first")
    return World(name, tuple(clients), facts, trace, reachable(edges, (1, 2, 3)), disclosure)
