"""Independent ledger invariants and a stricter, intervention-based sensitivity check."""
from collections import defaultdict
from dataclasses import replace

from culture import FORK, WEEKS, Change, decide, run
from measures import branches, sessions


def audit(world, log, policy, change=Change(), *, cut=False, pre_fork=Change()):
    """Reject invalid evidence instead of silently fixing counters or sorting a broken trace."""
    before = {}
    observed = {}
    if len(log) != WEEKS * len(world.people):
        raise ValueError("incomplete trace")
    ordered = ((week, who) for week in range(1, WEEKS + 1) for who in sorted(world.people))
    for key, d in zip(ordered, log, strict=True):
        if key != d.id or len(d.seen) != len(set(d.seen)):
            raise ValueError("duplicate, missing or unordered record")
        week, who = key
        intervention = change if week > FORK else pre_fork
        person, slot = world.people[who], world.slots[key]
        graph = world.shuffled if intervention.rewire else world.incoming
        eligible = set()
        if policy != "solo" and not (cut and week > FORK):
            for sender in graph[who]:
                source = observed.get((week - 1, sender))
                if (not source or not source.shared or sender == who
                        or source.subject == intervention.quiet_subject):
                    continue
                if intervention.close_bridge and slot.place != source.place:
                    continue
                if source.root and source.root == intervention.mute_root and sender in intervention.mute:
                    continue
                if intervention.block != (source.id, who):
                    eligible.add(source.id)
        if eligible != set(d.seen):
            raise ValueError("missing or unexpected deliveries")
        for source in d.seen:
            if (source not in observed or not observed[source].shared
                    or source[0] != week - 1 or source[1] == who):
                raise ValueError("future, missing or private source")
        e = d.session
        if not e:
            if d.without_signal:
                raise ValueError("silently discarded feasible choice")
            continue
        if (key != e.id or e.place != slot.place or e.minutes > slot.minutes
                or e.cost > slot.cash or (e.shared and not slot.can_share)
                or (who, e.subject) == intervention.stop):
            raise ValueError("invalid execution")
        previous = before.get((who, e.subject))
        if previous:
            kind = "revive" if week - previous.id[0] > 6 else "repeat"
            if (e.kind != kind or e.parent != previous.id or e.root != previous.root
                    or d.without_signal != (e.subject, e.form)):
                raise ValueError("repeat not autonomous")
        elif e.shared:
            raise ValueError("a first attempt is not a demonstration")
        elif e.kind == "start":
            if e.root != key or e.parent or d.without_signal != (e.subject, e.form):
                raise ValueError("false start")
        elif e.kind == "learn":
            if e.parent not in d.seen or not e.root:
                raise ValueError("no unique delivery")
            teacher = observed[e.parent]
            if e.root != teacher.root or e.subject != teacher.subject:
                raise ValueError("broken lineage")
            # Recompute this decision leaving every other delivery and budget intact.
            other = tuple(observed[k] for k in d.seen if k != e.parent)
            alt = decide(person, slot, before, key, other, policy, intervention).session
            if alt and alt.subject == e.subject:
                raise ValueError("non-pivotal teacher")
        elif e.kind != "unclear" or e.root or e.parent or not d.seen:
            raise ValueError("incorrect uncertainty")
        before[who, e.subject] = e
        observed[key] = e


def sensitivity(world, focus, log):
    """In a stop branch, remove one pupil's first pivotal receipt at a time.

    Keep the reference author and subject fixed even if the altered prefix would
    select a different line. Do not condition behaviour on being a 'keeper'.
    """
    learners = {}
    windows = defaultdict(set)
    for e in sessions(log):
        week, who = e.id
        if not focus.root or e.root != focus.root or who == focus.root[1]:
            continue
        if e.kind == "learn":
            learners[who] = e.parent
        if week > FORK and e.kind in ("repeat", "revive"):
            windows[who].add((week - FORK - 1) // 4)
    keep = {who: weeks for who, weeks in windows.items() if len(weeks) >= 2}
    stop = branches(world, focus)["stop"]
    distinct = []
    for who, weeks in keep.items():
        block = learners[who], who
        prefix = run(world, "trust", FORK, change=Change(block=block))
        tail = []
        run(world, "trust", start=prefix, change=replace(stop, block=block),
            observe=tail.append)
        same = {(e.id[0] - FORK - 1) // 4 for e in sessions(tail)
                if e.id[1] == who and e.subject == focus.subject}
        if len(weeks - same) >= 2:
            distinct.append(weeks - same)
    return {"tested": len(keep), "distinct": len(distinct),
            "strong": int(len(distinct) >= 2 and len(set().union(*distinct)) == 3)}
