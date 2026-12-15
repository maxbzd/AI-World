"""Learn a procedure, not a label: a short two-instruction language and interpreter."""
from __future__ import annotations

import itertools
import re
from functools import lru_cache
from dataclasses import dataclass

from source import ROOT, TOPICS, check, digest

N = 6
CAP = 6
ARMS = "ABCDE"
BASELINE = ("fifo", "first")
SIMPLE = ("tight", "first")
ORDER = {
    "fifo": "По очереди",
    "tight": "Сначала заявки с меньшим выбором",
    "waves": "Чередовать самый узкий и широкий выбор",
    "block": "Сначала заявки, чьи варианты меньше загружены",
    "echo": "Чередовать конец и начало очереди",
    "solo": "Сначала заявки с единственным вариантом",
}
PICK = {
    "first": "брать первый доступный вариант",
    "quiet": "брать наименее спорный у следующих",
    "back": "проверять варианты с конца",
    "shield": "беречь последний шанс следующих",
    "swap": "при тупике переместить одну пару на свободное место",
    "close": "брать вариант с ближайшим номером к заявке",
}
# Each entry maps a *recorded skill*, not a name/identity, to a transferable
# operation. No authored topic × skill solutions. Everything else abstains.
QUEUE_FROM = {
    "tight": ("risk", "finance", "planning", "logic", "pricing", "shopping"),
    "waves": ("music", "dance", "running", "fitness", "balance", "strategy"),
    "block": ("cleaning", "focus", "operations", "management", "automation"),
    "echo": ("listening", "writing", "editing", "story", "language", "speaking"),
    "solo": ("empathy", "service", "care", "repair", "teaching", "hiring"),
}
CHOICE_FROM = {
    "quiet": ("statistics", "research", "data", "marketing", "evidence", "sales"),
    "back": ("recovery", "testing", "reading", "gardening", "memory"),
    "shield": ("mentoring", "boundaries", "accounting", "audit", "projects", "resilience"),
    "swap": ("teamwork", "negotiation", "networking", "conflict", "procurement"),
    "close": ("design", "navigation", "drawing", "logistics", "driving", "transport"),
}
BRIDGE = {
    "tight": "риск остаться без замены",
    "waves": "чередование нагрузки и паузы",
    "block": "разбор простых участков до узких мест",
    "echo": "повтор с противоположного края",
    "solo": "первая помощь тем, у кого нет запасного пути",
    "quiet": "подсчёт конкурентов",
    "back": "обратный просмотр списка",
    "shield": "резерв на крайний случай",
    "swap": "договориться о короткой перестановке",
    "close": "сопоставить соседние позиции",
}
FALSIFY = "Отвергнуть, если за 12 проб меньше 3 дополнительных пар против очереди."
SKILLS = {k: (name, area) for k, name, area in re.findall(
    r'\("([a-z_]+)", "([^"]+)", "([^"]+)"\),',
    (ROOT / "core/src/life.rs").read_text(encoding="utf8").split("];", 1)[0])}
check(all(s in SKILLS for g in (QUEUE_FROM, CHOICE_FROM) for v in g.values() for s in v),
      "skill catalogue changed")


def boards(key, split, count):
    """Six compatible-resource sets; share congestion, not outcomes, across splits."""
    profile = bytes.fromhex(digest([key, "congestion"]))
    for i in range(count):
        out = []
        for row in range(N):
            bits = bytes.fromhex(digest([key, split, i, row]))
            # Some slots are popular; a request may have no matches.
            out.append(tuple(j for j in range(N)
                             if bits[j] < 25 + profile[j] // 3 + bits[7] // 4))
        yield tuple(out)


def apply(plan, board):
    """Return one resource index or -1 per request. Ties follow input order."""
    order, pick = plan
    check(order in ORDER and pick in PICK, "unknown operation")
    check(len(board) == N and all(tuple(sorted(set(row))) == row
          and all(type(j) is int and 0 <= j < N for j in row) for row in board), "bad matrix")
    pending = list(range(N))
    if order in ("tight", "waves"):
        pending.sort(key=lambda i: len(board[i]))
    elif order == "solo":
        pending.sort(key=lambda i: len(board[i]) != 1)
    elif order == "block":
        load = [sum(j in row for row in board) for j in range(N)]
        pending.sort(key=lambda i: sum(load[j] for j in board[i]))
    result = [-1] * N

    def free(i):
        return [j for j in board[i] if j not in result]

    while pending:
        end = (order == "waves" and len(pending) % 2 == 1
               or order == "echo" and len(pending) % 2 == 0)
        i = pending.pop(-1 if end else 0)
        options = free(i)
        if not options:
            if pick == "swap":
                for j in board[i]:
                    old = result.index(j)
                    spare = free(old)
                    if spare:
                        result[old], result[i] = spare[0], j
                        break
            continue
        if pick == "quiet":
            chosen = min(options, key=lambda j: sum(j in board[k] for k in pending))
        elif pick == "shield":
            chosen = min(options, key=lambda j: sum(free(k) == [j] for k in pending))
        elif pick == "close":
            chosen = min(options, key=lambda j: abs(i - j))
        elif pick == "back":
            chosen = options[-1]
        else:
            chosen = options[0]
        result[i] = chosen
    return tuple(result)


# Independent stress probes, no participant histories or evaluation matrices.
PROBES = tuple(boards("58.audit", "v1", 96))


@lru_cache(maxsize=128)
def fingerprint(plan):
    return digest([apply(plan, board) for board in PROBES])


def source_pairs(case):
    """Require two distinct areas, neither the target skill. No lookahead."""
    by_skill = {}
    for x in case["lessons"]:
        check(x["who"] == case["who"] and x["seq"] < case["seq"] and
              0 < case["at"] - x["at"] <= 129600 and x["minutes"] > 0, "bad provenance")
        if x["subject"] != case["a"]["field"]:
            by_skill[x["subject"]] = x
    for q, p in itertools.product(QUEUE_FROM, CHOICE_FROM):
        sources = [(by_skill[s], by_skill[t]) for s in QUEUE_FROM[q] if s in by_skill
                   for t in CHOICE_FROM[p] if t in by_skill and SKILLS[s][1] != SKILLS[t][1]]
        if sources:
            # Newest supporting pair; aliases do not make the mechanism count twice.
            yield (q, p), max(sources, key=lambda v: sum(x["at"] for x in v))


def pool(case):
    key = (case["seed"], case["seq"])
    known = {fingerprint(BASELINE)}
    candidates = {}
    for plan, evidence in sorted(source_pairs(case), key=lambda x: digest([key, "pool", x[0]])):
        if fingerprint(plan) not in known:
            known.add(fingerprint(plan))
            candidates[plan] = evidence
            if len(candidates) == CAP:
                break
    return candidates


def gain(baseline, observed):
    change = displaced = 0
    for before, after in zip(baseline, observed, strict=True):
        change += before.count(-1) - after.count(-1)
        displaced += sum(x != -1 and y == -1 for x, y in zip(before, after, strict=True))
    return change, displaced


@dataclass(frozen=True)
class Candidate:
    plan: tuple | None
    reason: str
    evidence: tuple = ()
    tested: int = 0


def search(pool, seen, base):
    if not pool:
        return Candidate(None, "нет двух подходящих источников")
    if not any(-1 in row for row in base):
        return Candidate(None, "нет пропусков")
    ranked = []
    for plan in pool:
        delta, lost = gain(base, (apply(plan, b) for b in seen))
        ranked.append((delta, -lost, plan))
    delta, _, best = max(ranked, key=lambda x: x[:2])
    if delta <= 0:
        return Candidate(None, "нет выигрыша на открытых досках", tested=len(pool))
    return Candidate(best, "", pool[best], len(pool))


def propose(case, seen):
    """The closed split is deliberately not an argument."""
    check(len(seen) == 8, "calibration budget")
    available = pool(case)
    key = (case["seed"], case["seq"])
    control = {}
    known = {fingerprint(BASELINE)}
    for plan in sorted(itertools.product(QUEUE_FROM, CHOICE_FROM),
                       key=lambda x: digest([key, "impersonal", x])):
        if len(control) == len(available):
            break
        if fingerprint(plan) not in known:
            control[plan] = ()
            known.add(fingerprint(plan))
    check(len(control) == len(available), "unequal capacity")
    base = [apply(BASELINE, b) for b in seen]
    offer = Candidate(None, "нет двух подходящих источников")
    if available:
        take = min(available, key=lambda x: digest([key, "draw", x]))
        offer = Candidate(take, "", available[take])
    return (dict(A=Candidate(BASELINE, ""), B=offer, C=search(available, seen, base),
                 D=Candidate(SIMPLE, ""), E=search(control, seen, base)),
            len(available), sum(x.count(-1) for x in base))


def describe(case, candidate):
    """A proposal ready for Propose. The stock row passes through unchanged."""
    a = case["a"]
    if not candidate.plan:
        return None
    if candidate.plan == BASELINE:
        return a.copy()
    q, p = candidate.plan
    audience, supply = TOPICS[a["need"]]
    method = f"6×6: {supply}. {ORDER[q]}; {PICK[p]}. {FALSIFY}"
    title = f"{audience}: {BRIDGE[q] if q in BRIDGE else ORDER[q]}"
    check(len(method) <= 240 and len(title) <= 64, "proposal too long")
    return dict(a, title=title, method=method)
