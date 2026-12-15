"""Conduct paired trials; only the scorer and the phone service can inspect facts."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from statistics import mean

from local import CALL_MINUTES, Belief, Client, Observation, Question, Read, action, forecast
from network import EARLY, END, LATE, SHOP, UPDATE, Fact, World, build, grade, status

ARMS = ("silent", "count", "sources", "no_fix", "no_call", "cohort")


@dataclass(frozen=True)
class Decision:
    at: int
    prior: Belief
    belief: Belief
    tried: bool
    choice: str
    actual: bool | None
    loss: int | None          # minutes, including the phone call if known
    reserved: bool = False   # call added by the forecast-at-deadline rule


def loss(choice, truth, tried):
    if truth is None:
        return None
    avoidable = {"visit": 0 if truth else 30, "alternative": 16 if truth else 0,
                 "defer": 10, "idle": 0}
    return avoidable[choice] + CALL_MINUTES * tried


def play(client: Client, question: Question, facts: tuple[Fact, ...],
         inbox: tuple[Read, ...], arm: str) -> tuple[Decision, ...]:
    """Environment, not a resident API. Seal each decision before the next round."""
    if arm not in ARMS:
        raise ValueError(arm)
    method = arm if arm in ("count", "cohort") else "sources"
    if arm == "silent":
        inbox = ()
    def predict(p, q, now, delivered, observed):
        return forecast(p, q, now, delivered, method, observed)

    return simulate(client, question, facts, inbox, predict, call=(arm != "no_call"))


def simulate(client: Client, question: Question, facts: tuple[Fact, ...], inbox,
             predict: Callable[..., Belief], *, call: bool = True,
             reserve: bool = False) -> tuple[Decision, ...]:
    """Environment. 'predict' never sees facts or mail from after the snapshot."""
    observed = ()
    decisions = []
    for at in (EARLY, LATE):
        start = at - CALL_MINUTES
        arrived = tuple(m for m in inbox if m.at <= start)
        early_client = replace(client, history=tuple(h for h in client.history
                                                     if h.known_at <= start))
        prior = predict(early_client, question, start, arrived, observed)
        can_check = call and question.active(start) and question.active(at)
        tried = action(early_client, prior, offer_call=can_check) == "check"
        reserved = False
        if can_check and reserve and not tried and early_client.phone and early_client.needs_job:
            # Time advances, the available information does not. At this point no call
            # was made and no message after 'start' has been delivered to the predictor.
            projected = predict(early_client, question, at, arrived, observed)
            reserved = action(early_client, projected, offer_call=True) == "check"
            tried = reserved
        if tried:
            reply = status(facts, question, at)
            if reply is not None:
                observed += (Observation(question, client.uid, at, reply),)
        belief = predict(client, question, at, tuple(m for m in inbox if m.at <= at), observed)
        choice = action(client, belief)
        truth = status(facts, question, at)
        decisions.append(Decision(at, prior, belief, tried, choice, truth,
                                  loss(choice, truth, tried), reserved))
        # Visiting reveals the state only AFTER making (and paying for) this choice.
        if choice == "visit" and truth is not None:
            observed += (Observation(question, client.uid, at, truth),)
    return tuple(decisions)


def score(data, arm: str, d: Decision):
    data["decisions"] += 1
    data[f"{arm}.calls"] += d.tried
    data[f"{arm}.{d.choice}"] += 1
    if d.actual is None:
        data[f"{arm}.unknown"] += 1
        return
    p = d.belief.p_open
    data[f"{arm}.known"] += 1
    data[f"{arm}.loss"] += d.loss
    data[f"{arm}.wasted"] += d.choice == "visit" and not d.actual
    data[f"{arm}.brier"] += (p - d.actual) ** 2
    data[f"{arm}.before"] += (d.prior.p_open - d.actual) ** 2
    bucket = min(4, int(p * 5))
    data[f"{arm}.{bucket}.n"] += 1
    data[f"{arm}.{bucket}.p"] += p
    data[f"{arm}.{bucket}.open"] += d.actual


def probe(data, person, labels, messages, world):
    """Score hidden dependence without supplying any of the labels to forecast()."""
    original = tuple(m for m in messages if labels[m.uid] == "first" and m.at <= EARLY)
    actual = status(world.facts, SHOP, EARLY)
    if len(original) > 1 and world.disclosure == "byline" and actual is not None:
        data["masked"] += 1
        for method in ("count", "sources", "cohort"):
            b = forecast(person, SHOP, EARLY, original, method)
            data[f"{method}.overcount"] += len(b.evidence) > 1
            data[f"{method}.confident_error"] += abs(b.p_open - actual) >= .8
        # Same evidence, but the relays re-date their versions by up to two minutes.
        jittered = tuple(replace(m, claim=replace(m.claim, issued=m.claim.issued + m.speaker % 3))
                         for m in original)
        b = forecast(person, SHOP, EARLY, jittered, "cohort")
        data["jitter_overcount"] += len(b.evidence) > 1

    other = tuple(m for m in messages if labels[m.uid].startswith("independent-")
                  and m.at <= EARLY)
    if len(other) == 2 and other[0].claim.opened == other[1].claim.opened:
        data["independent"] += 1
        for method in ("sources", "cohort"):
            b = forecast(person, SHOP, EARLY, other, method)
            data[f"{method}.false_merge"] += len(b.evidence) < 2


def examine(world: World, decisions=None) -> Counter:
    data = Counter(worlds=1, potential=len(world.potential))
    trace = world.trace
    labels = {n.uid: trace.root(n.uid) for n in trace.nodes.values()}
    first = trace.nodes["first"].claim
    if "fix" in trace.nodes:
        data["correction_worlds"] += 1
        data[grade(world.facts, first, UPDATE)] += 1
    delivered = trace.reads((c.uid for c in world.clients), END)
    for person in sorted(world.clients, key=lambda c: c.uid):
        messages = delivered[person.uid]
        if messages and person.uid not in world.potential:
            raise AssertionError("reader outside potential reach")
        data["early_reach"] += any(m.at <= EARLY for m in messages)
        data["reach"] += bool(messages)
        fixed = [m.at for m in messages if labels[m.uid] == "fix"]
        received = min(fixed, default=END + 1)
        original = tuple(m for m in messages if labels[m.uid] == "first" and m.at < UPDATE)
        if original and "fix" in trace.nodes:
            data["eligible"] += 1
            data["received"] += received <= END
            data["late"] += LATE < received <= END
            data["delay"] += min(received, END) - UPDATE
        probe(data, person, labels, messages, world)
        regular = tuple(m for m in messages if labels[m.uid] != "fix")
        pairs = {}
        for arm in ARMS:
            inbox = regular if arm == "no_fix" else messages
            pairs[arm] = play(person, SHOP, world.facts, inbox, arm)
            for d in pairs[arm]:
                score(data, arm, d)
        if decisions is not None:
            decisions[person.uid] = pairs
        full, omitted = pairs["sources"], pairs["no_fix"]
        if full[0] != omitted[0] or (received > LATE and full[1] != omitted[1]):
            raise AssertionError("correction influenced a non-recipient")
        data["second"] += 1
        data["call_changed"] += full[1].choice != pairs["no_call"][1].choice
        data["seen_fix"] += received <= LATE
        data["changed"] += full[1].choice != omitted[1].choice
        if full[1].loss is not None:
            data["improved"] += full[1].loss < omitted[1].loss
            data["worse"] += full[1].loss > omitted[1].loss
            data["known_second"] += 1
    return data


def run(split: str, count: int, clustered: bool):
    rows = []
    for i in range(count):
        name = f"{split}/{i}"
        world = build(name, clustered)
        first, second = {}, {}
        row = examine(world, first)
        replay = build(name, clustered)
        if (row != examine(replay, second) or first != second
                or world.trace.nodes != replay.trace.nodes
                or world.clients != replay.clients or world.facts != replay.facts):
            raise AssertionError(f"A/A mismatch: {name}")
        rows.append(row)
    return rows


def macro(rows, arm, metric):
    return mean(row[f"{arm}.{metric}"] / row[f"{arm}.known"] for row in rows)
