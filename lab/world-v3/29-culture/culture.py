"""A small, synchronous, weekly experiment. No I/O, no use of the observer as memory."""
from dataclasses import dataclass
from random import Random
from typing import Callable

# (minutes, base UAH), life.rs ACTIVITIES before inflation or subscription.
FORM = {"book": (75, 0), "course": (90, 150), "practice": (90, 0), "video": (45, 0)}
SUBJECTS = ("drawing", "music", "writing", "craft", "gardening", "coding")
DEMO = 15  # additional time to show the technique, not a game action
WEEKS = 24
FORK = 12
POLICIES = ("solo", "likes", "trust", "likes_flex", "trust_exact")
# Comparable, stable within a world across all continuations.
ID = tuple[int, int]  # week, actor
Choice = tuple[str, str]  # subject, form


@dataclass(frozen=True)
class Person:
    home: str
    taste: tuple[int, ...]
    style: tuple[int, ...]
    trust: tuple[int, ...]
    openness: int


@dataclass(frozen=True)
class Slot:
    place: str
    minutes: int
    cash: int
    outside: int
    needs: tuple[int, ...]
    can_share: bool
    likes: int
    outcome: int


@dataclass(frozen=True)
class World:
    people: dict[int, Person]
    slots: dict[ID, Slot]
    incoming: dict[int, tuple[int, ...]]
    shuffled: dict[int, tuple[int, ...]]


def network(order):
    """Four local contacts on a ring and one bridge. Relabelling preserves both degrees."""
    n = len(order) // 2
    result = {}
    for i, who in enumerate(order):
        base = i // n * n
        local = tuple(order[base + (i + d) % n] for d in (-2, -1, 1, 2))
        result[who] = local + (order[(i + n) % len(order)],)
    return result


def make_world(seed: int, n: int = 24) -> World:
    if n < 10 or n % 2:
        raise ValueError("Two equal rings with at least five people each")
    rng = Random(seed)
    ids = list(range(1, n + 1))
    rng.shuffle(ids)
    incoming = network(ids)
    people = {}
    slots = {}
    for i, who in enumerate(ids):
        home = "AB"[i // (n // 2)]
        people[who] = Person(home, tuple(rng.randrange(33) for _ in SUBJECTS),
                             tuple(rng.randrange(16) for _ in FORM),
                             tuple(4 * rng.randrange(9) for _ in range(n)), rng.randrange(101))
        for week in range(1, WEEKS + 1):
            place = home if rng.randrange(5) else ("B" if home == "A" else "A")
            slots[week, who] = Slot(
                place, rng.choice((0, 45, 60, 75, 90, 105, 120, 150, 180)),
                rng.choice((0, 0, 100, 150, 250)), rng.randrange(39, 63),
                tuple(rng.randrange(24) for _ in SUBJECTS),
                rng.randrange(100) < people[who].openness,
                (1 << rng.randrange(9)) - 1, rng.randrange(-10, 10))
    rng.shuffle(ids)
    return World(people, slots, incoming, network(ids))


@dataclass(frozen=True)
class Session:
    id: ID
    place: str
    subject: str
    form: str
    kind: str
    root: ID | None  # None: no unique source
    parent: ID | None  # last own session or pivotal demonstration
    feedback: int
    shared: bool
    likes: int

    @property
    def minutes(self):
        return FORM[self.form][0] + (DEMO if self.shared else 0)

    @property
    def cost(self):
        return FORM[self.form][1]


@dataclass(frozen=True)
class Decision:
    id: ID
    seen: tuple[ID, ...]
    without_signal: Choice | None
    session: Session | None


@dataclass(frozen=True)
class State:
    week: int
    memory: dict[tuple[int, str], Session]
    demos: tuple[Session, ...]


@dataclass(frozen=True)
class Change:
    stop: tuple[int, str] | None = None  # stop only the author's focal activity
    close_bridge: bool = False
    rewire: bool = False
    mute: frozenset[int] = frozenset()
    mute_root: ID | None = None
    block: tuple[ID, int] | None = None  # a single source session to a single viewer
    quiet_subject: str | None = None  # hold only this topic's deliveries, not its sessions


def contacts(world, state, policy, change):
    """Synthetic one-week deliveries. Count either a delivery or none, never 'likes' viewers."""
    graph = world.shuffled if change.rewire else world.incoming
    sent = {}
    for event in state.demos:
        when, author = event.id
        if when != state.week or not event.shared or author in sent:
            raise ValueError("invalid, duplicate or non-current demo")
        sent[author] = event
    for who, peers in graph.items():
        if policy == "solo":
            yield who, ()
            continue
        place = world.slots[state.week + 1, who].place
        visible = []
        for source in sorted(set(peers) - {who}):
            event = sent.get(source)
            if (not event or event.subject == change.quiet_subject
                    or (change.close_bridge and event.place != place)):
                continue
            if change.mute_root is not None and event.root == change.mute_root and source in change.mute:
                continue
            if change.block != (event.id, who):
                visible.append(event)
        yield who, tuple(visible)


def menu(person, slot, history, who, week, stop):
    options = {}
    for i, topic in enumerate(SUBJECTS):
        if (who, topic) == stop:
            continue
        last = history.get((who, topic))
        experience = 0
        if last:
            age = week - last.id[0]
            if age <= 0:
                raise ValueError("memory from the future")
            experience = (last.feedback * 2 + 12) * max(0, 7 - age) // 6
        for j, (form, (minutes, price)) in enumerate(FORM.items()):
            if slot.minutes >= minutes and slot.cash >= price:
                options[topic, form] = (person.taste[i] + slot.needs[i] + person.style[j]
                                        + experience - minutes // 15 - price // 30)
    return options


def select(person, slot, options, history, who, seen, policy):
    """No signal can claim a choice the person would have made independently."""
    best = max(options, key=lambda c: (options[c], c), default=None)
    own = best if best and options[best] > slot.outside else None
    threshold = options[own] if own else slot.outside
    bids = []
    for source in seen:
        topic = source.subject
        if (who, topic) in history or (own and own[0] == topic):
            continue
        if policy in ("trust", "trust_exact"):
            boost = person.trust[source.id[1] - 1]
        else:
            boost = 4 * source.likes.bit_length()
        choice = topic, source.form
        if policy in ("trust", "likes_flex"):
            choice = max((c for c in options if c[0] == topic),
                         key=lambda c: (options[c], c), default=None)
        if choice in options and options[choice] + boost > threshold:
            bids.append((options[choice] + boost, choice, source.id, source))
    if not bids:
        return own, own, None, False
    bids.sort(reverse=True)
    _, chosen, _, teacher = bids[0]
    # A second sufficient source or an unknown root breaks attribution.
    unclear = (len(bids) > 1 and bids[1][1][0] == chosen[0]) or teacher.root is None
    return own, chosen, teacher, unclear


def decide(person, slot, memory, key, seen, policy, change):
    week, who = key
    if policy == "solo":
        seen = ()
    options = menu(person, slot, memory, who, week, change.stop)
    own, choice, teacher, unclear = select(person, slot, options, memory, who, seen, policy)
    event = None
    if choice:
        topic, form = choice
        last = memory.get((who, topic))
        if last:
            kind = "revive" if week - last.id[0] > 6 else "repeat"
            parent, root = last.id, last.root
        elif unclear:
            kind, parent, root = "unclear", None, None
        elif teacher:
            kind, parent, root = "learn", teacher.id, teacher.root
        else:
            kind, parent, root = "start", None, key
        # Experience unlocks a voluntary demonstration; it doesn't guarantee a pupil.
        shared = bool(last and slot.can_share and slot.minutes >= FORM[form][0] + DEMO)
        event = Session(key, slot.place, topic, form, kind, root, parent,
                        slot.outcome, shared, slot.likes if shared else 0)
    return Decision(key, tuple(s.id for s in seen), own, event)


def run(world: World, policy: str, end: int = WEEKS, *, start: State | None = None,
        change: Change = Change(), observe: Callable[[Decision], None] | None = None) -> State:
    state = start or State(0, {}, ())
    if not state.week <= end <= WEEKS or policy not in POLICIES:
        raise ValueError("invalid horizon or policy")
    for week in range(state.week + 1, end + 1):
        decisions = []
        for who, seen in contacts(world, state, policy, change):
            key = week, who
            decisions.append(decide(world.people[who], world.slots[key], state.memory,
                                    key, seen, policy, change))
        # No reads from this week's other decisions, even when observing or forking.
        history = state.memory.copy()
        shared = []
        for d in sorted(decisions, key=lambda decision: decision.id):
            if event := d.session:
                history[d.id[1], event.subject] = event
                if event.shared:
                    shared.append(event)
            if observe:
                observe(d)
        state = State(week, history, tuple(shared))
    return state
