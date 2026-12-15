"""Post-hoc observers. None of these labels is an input to an individual's scores."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from math import sqrt
from random import Random
from statistics import fmean

from culture import FORK, WEEKS, Change, Decision, ID, run


@dataclass(frozen=True)
class Focus:
    root: ID | None
    subject: str | None
    relay: int | None


def sessions(log):
    return [d.session for d in log if d.session]


def focal(prefix: list[Decision]) -> Focus:
    if any(d.id[0] > FORK for d in prefix):
        raise ValueError("the focal line must be selected before follow-up")
    events = sessions(prefix)
    learned = Counter(e.root for e in events if e.kind == "learn")
    starts = {e.id: e.subject for e in events if e.kind == "start"}
    if not starts:
        return Focus(None, None, None)
    root = min(starts, key=lambda start: (-learned[start], start))
    demos = {e.id for e in events if e.root == root and e.shared and e.id[1] != root[1]}
    views = Counter(k[1] for d in prefix for k in d.seen if k in demos)
    relay = min(views, key=lambda who: (-views[who], who), default=None)
    return Focus(root, starts[root], relay)


def branches(world, focus):
    owner = focus.root[1] if focus.root else None
    return {
        "keep": Change(),
        "stop": Change(stop=(owner, focus.subject) if owner else None),
        "closed": Change(close_bridge=True),
        "rewired": Change(rewire=True),
        "mute_one": Change(mute=frozenset([focus.relay]) if focus.relay else frozenset(),
                           mute_root=focus.root),
        "mute_peers": Change(mute=frozenset(set(world.people) - {owner}), mute_root=focus.root),
    }


def compare(world, policy):
    prefix = []
    state = run(world, policy, FORK, observe=prefix.append)
    focus = focal(prefix)
    for name, change in branches(world, focus).items():
        if policy != "trust" and name not in ("keep", "stop"):
            continue
        log = prefix.copy()
        run(world, policy, start=state, change=change, observe=log.append)
        yield name, focus, log
    if policy == "trust":
        log = prefix.copy()
        run(world, "solo", start=state, observe=log.append)
        yield "cut_all", focus, log


def continuation(events, root):
    windows = defaultdict(set)
    if root:
        for e in events:
            week, who = e.id
            if (e.root == root and week > FORK and who != root[1]
                    and e.kind in ("repeat", "revive")):
                windows[who].add((week - FORK - 1) // 4)
    keepers = [w for w in windows.values() if len(w) >= 2]
    sustained = len(keepers) >= 2 and len(set().union(*keepers)) == 3
    return len(keepers), int(sustained)


def adapted(events):
    """Yield teacher, first local adoption, first independent local repeat."""
    by_id = {e.id: e for e in events}
    pending = {}
    for e in events:
        key = e.id[1], e.subject, e.place, e.form
        if e.kind == "learn":
            source = by_id[e.parent]
            if e.place != source.place and e.form != source.form:
                pending[key] = source, e
        elif e.kind in ("repeat", "revive") and key in pending:
            yield *pending.pop(key), e


def metrics(log, focus, population):
    events = sessions(log)
    line = [e for e in events if focus.root and e.root == focus.root]
    after = [e for e in line if e.id[0] > FORK]
    prelearn = any(e.kind == "learn" and e.id[0] <= FORK for e in line)
    lost = prelearn and not any(e.id[0] > WEEKS - 6 for e in line)
    keepers, stable = continuation(line, focus.root)
    learned = {(e.id[1], e.subject) for e in events if e.kind == "learn"}
    carried = {e.id[1] for e in events if e.kind in ("repeat", "revive")
               and (e.id[1], e.subject) in learned}
    # A naive observer would connect anyone starting the same topic one week later.
    posted = {(e.id[0], e.subject) for e in events if e.shared}
    naive = [e for e in events if e.kind in ("start", "learn", "unclear")
             and (e.id[0] - 1, e.subject) in posted]
    exposure = Counter(key[1] for d in log for key in d.seen)
    total = exposure.total()
    return {
        "sessions": len(events),
        "minutes": sum(e.minutes for e in events),
        "uah": sum(e.cost for e in events),
        "shows": sum(e.shared for e in events),
        "views": total,
        "hhi": sum((n / total) ** 2 for n in exposure.values()) if total else None,
        "learned": len(learned),
        "carriers": len(carried),
        "local": sum(1 for _ in adapted(events)),
        "local_new": sum(1 for _, e, _ in adapted(events) if e.id[0] > FORK),
        "naive": len(naive),
        "false_matches": sum(e.kind == "start" for e in naive),
        "unclear": sum(e.kind == "unclear" for e in events),
        "revivals": sum(e.kind == "revive" for e in events),
        "prelearn": int(prelearn),
        "relay": int(focus.relay is not None),
        "lost": int(lost),
        "stable": stable,
        "keepers": keepers,
        "outside": population - len({e.id[1] for e in line}),
        "forms_A": len({e.form for e in after if e.place == "A"}),
        "forms_B": len({e.form for e in after if e.place == "B"}),
        "new_pupils": sum(e.kind == "learn" for e in after),
    }


def wilson(success, n):
    if not n:
        return None
    z = 1.96
    p = success / n
    midpoint = p + z * z / (2 * n)
    half = z * sqrt((p * (1 - p) + z * z / (4 * n)) / n)
    return [round((midpoint + s * half) / (1 + z * z / n), 5) for s in (-1, 1)]


def paired(a, b):
    if not a or len(a) != len(b):
        raise ValueError("expected equal non-empty lists of paired worlds")
    diff = [x - y for x, y in zip(a, b)]
    rng = Random(29)
    bootstrap = sorted(fmean(rng.choices(diff, k=len(diff))) for _ in range(4000))
    return {"delta": round(fmean(diff), 5), "lo": round(bootstrap[99], 5),
            "hi": round(bootstrap[3899], 5), "positive": sum(d > 0 for d in diff),
            "negative": sum(d < 0 for d in diff), "ties": diff.count(0)}
