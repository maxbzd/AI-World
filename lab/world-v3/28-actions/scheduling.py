"""Trusted fixture constraints, observable notices and bounded packing.

Only current receipts reach choose_contact(). Hidden opening times and
future consent remain in experiment.react(), not the owner-side policy.
"""
from dataclasses import dataclass, replace
import re

from planner import MAX_PEERS, MAX_WINDOWS, REPLY_WINDOWS, choose


WINDOW = 120
TURN = 60
CONTACTS = (2, 3)
BATCH_SAFE = frozenset({"invite", "release", "notice", "rest"})
NOTICE_PATTERN = re.compile(
    r"Окно ответа с (0|[1-9][0-9]?); сообщение актуально до (0|[1-9][0-9]?)\."
)


@dataclass(frozen=True)
class Announcement:
    peer: int
    opens_at: int
    expires_at: int
    seq: int = 0
    minute: int = 0

    def __post_init__(self):
        if (type(self.peer) is not int or self.peer not in CONTACTS
                or type(self.opens_at) is not int or not 1 <= self.opens_at <= MAX_WINDOWS
                or type(self.expires_at) is not int or not 0 <= self.expires_at <= MAX_WINDOWS):
            raise ValueError("invalid availability statement")

    def text(self):
        return f"Окно ответа с {self.opens_at}; сообщение актуально до {self.expires_at}."


@dataclass(frozen=True)
class Conditions:
    # opens_at is trusted by the *participant* and hidden from the planner.
    opens_at: tuple = (0, 0)
    announcements: tuple = ()
    owner_minutes: tuple = (TURN,) * MAX_WINDOWS

    def __post_init__(self):
        if (len(self.opens_at) != MAX_PEERS
                or any(type(w) is not int or not 0 <= w <= MAX_WINDOWS for w in self.opens_at)
                or len(self.owner_minutes) != MAX_WINDOWS
                or any(type(n) is not int or not 0 <= n <= TURN for n in self.owner_minutes)
                or len(self.announcements) > MAX_PEERS
                or any(type(a) is not Announcement for a in self.announcements)
                or len({a.peer for a in self.announcements}) != len(self.announcements)):
            raise ValueError("invalid scheduler fixture")


@dataclass(frozen=True)
class Policy:
    pack: bool
    fallback: int = CONTACTS[0]
    calendar: bool = False

    def __post_init__(self):
        if type(self.fallback) is not int or self.fallback not in CONTACTS:
            raise ValueError("invalid fallback contact")


POLICIES = {
    "graph": Policy(pack=False),
    "pack": Policy(pack=True),
    "reverse": Policy(pack=True, fallback=3),
    "calendar": Policy(pack=True, calendar=True),
}


def announce(journal, contacts):
    """Independent synthetic availability notices before the first decision.

    Uses real Message, not ProjectReply. Times and payload are supplied by the
    experiment fixture, never by the goal or by the owner-side planner.
    """
    for a in sorted(contacts, key=lambda a: a.peer):
        minute = 1 + (a.peer - CONTACTS[0]) * 30
        journal.act(f"availability:{a.peer}", minute, a.peer, "Доступность",
                    [dict(kind="message", to=1, text=a.text())])


def delivered(origin, records, now):
    """Recover typed observations only from a separate, audited prelude.

    A simulation statement can be mistaken. Receipt validity only proves
    who sent it, who got it, and when. This is not a general message parser.
    """
    observed = []
    previous = origin["state"]
    last_end = -1
    for seq, row in enumerate(records, origin["seq"] + 1):
        stamp = row["minute"]
        if stamp > now:
            break
        event, state = row["event"], row["state"]
        batch = event["actions"]
        old = previous
        if (row["seq"] != seq or not last_end <= stamp < TURN
                or event["type"] != "action_resolved" or len(batch) != 1
                or event["id"] not in CONTACTS or event["id"] not in old["known"]
                or event["id"] not in old["available"]):
            raise ValueError("invalid provenance for availability")
        peer, action = event["id"], batch[0]
        p = action["primitive"]
        text = p.get("text", "")
        m = NOTICE_PATTERN.fullmatch(text)
        fx = [(who, d) for who, d in action["effects"] if d["type"] == "message"]
        inbox = state["owner_inbox"].get(str(peer))
        if (not action["ok"] or p["kind"] != "message" or p.get("to") != 1 or not m
                or not 0 < action["minutes"] <= 25 or stamp + action["minutes"] > TURN
                or any(d["type"] == "cash" for _, d in action["effects"])
                or state["cash"] != old["cash"] or state["projects"] != old["projects"]
                or inbox is None or inbox["out"] or inbox["text"] != text
                or fx != [(peer, {"type": "message", "to": 1, "text": text})]
                or peer in {x.peer for x in observed}):
            raise ValueError("unverified availability receipt")
        observed.append(Announcement(peer, int(m[1]), int(m[2]), seq, stamp))
        previous, last_end = state, stamp + action["minutes"]
    return tuple(observed)


def choose_contact(policy, view, observations, window):
    """No statement creates a contact or predicts acceptance.

    We prefer a stated next window, then unknown, then a positive delay
    (short over long). Expired statements and future receipts have no vote.
    """
    viable = (set(view.contacts) & set(view.active) & set(CONTACTS)) - set(view.tried)
    if not policy.calendar:
        return policy.fallback, ()
    current = {a.peer: a for a in observations
               if a.peer in viable and a.seq > 0 and 0 <= a.minute <= window * WINDOW + TURN
               and window < a.expires_at}
    if not viable:
        return policy.fallback, ()

    def rank(peer):
        if peer not in current:
            return 1, 0, peer != policy.fallback, peer
        # Next participant window follows the owner invitation. Promise
        # a fair wait, even when the statement suggests a shorter wait.
        delay = max(1, current[peer].opens_at - window)
        category = 0 if delay == 1 else 2 if delay <= REPLY_WINDOWS else 3
        return category, delay, peer != policy.fallback, peer

    return min(viable, key=rank), tuple(sorted(a.seq for a in current.values()))


def timed(step):
    # Same upper bound as Judge::post after clipping; registration tests
    # assert the actual returned time. Fixed other reservations are kept.
    if step and step.operation == "release":
        return replace(step, max_minutes=15 + min(len(step.primitive["text"]), 500) // 12)
    return step


def collect(policy, choice, goal, order, view, window, material, preferred, budget):
    """Return the batch plus extra scans. Dependencies never run inside a batch."""
    first = timed(choice.step)
    if first is None:
        return [], ()
    batch = [first] if first.max_minutes <= budget else []
    if not policy.pack or (batch and first.operation not in BATCH_SAFE):
        return batch, ()

    scans = []
    left = budget - sum(s.max_minutes for s in batch)
    for op in ("notice", "rest"):
        if left == 0:
            break
        if op == first.operation or op not in order:
            continue
        extra = choose("graph", goal, [op], view, window, material, preferred)
        scans.extend(extra.visited)
        candidate = extra.step
        if candidate and candidate.max_minutes <= left:
            batch.append(candidate)
            left -= candidate.max_minutes
    assert len(batch) <= 4 and sum(s.max_minutes for s in batch) <= budget
    assert len(batch) < 2 or all(s.operation in BATCH_SAFE and s.reserve_minor == 0
                                for s in batch)
    return batch, tuple(scans)
