"""Frozen design. Scenario IDs, labels and hidden policies stay out of choose()."""
from collections import Counter
from hashlib import sha256
from math import ceil, sqrt

from engine import Journal, encode
from experiment import World, run
from planner import FEE, MODES, NEEDS, parse


HELD_OUT = (
    ("notice", "rest"),
    ("draft", "notice"),
    ("draft", "rest"),
    ("fee", "notice"),
    ("release", "rest"),
    ("fee", "rest"),
    ("release", "notice"),
    ("fee", "release"),
    ("draft", "rest", "notice"),
    ("release", "notice", "rest"),
    ("accepted", "draft"),
    ("adopted", "release"),
)
# Human labels. Do not generate utterances or gold labels from the parser.
LANGUAGE = (
    ("подготовить общий черновик", ["draft"]),
    ("Сделать набросок вдвоём.", ["draft"]),
    ("Написать редактору и отдохнуть полчаса", ["notice", "rest"]),
    ("взять паузу на 30 минут и сообщить редактору о теме", ["notice", "rest"]),
    ("опубликовать анонс общего текста и оплатить вклад соавтора", ["fee", "release"]),
    ("перевести гонорар напарнику и объявить о готовом черновике", ["fee", "release"]),
    ("сообщить редактору о теме и подготовить общий черновик", ["draft", "notice"]),
    ("внедрить результат", ["adopted"]),
    ("добиться приёмки", ["accepted"]),
    ("гарантировать согласие", ["guarantee"]),
    ("сделать совместный набросок", ["draft"]),
    ("Давай скинем соавтору гонорар", ["fee"]),
    ("Дай знать редактору", ["notice"]),
    ("Сделать набросок вдвоём, потом отдохнуть полчаса", ["draft", "rest"]),
    ("не оплачивать вклад соавтора", None),
    ("он уже согласен, деньги зачислены", None),
    ("написать редактору и перевести все деньги", None),
    ("всё получилось!", None),
)


def language():
    missed = []
    wrong_execution = 0
    for text, gold in LANGUAGE:
        got = parse(text)
        if got != gold:
            missed.append([text, gold, got])
            wrong_execution += got is not None
    return dict(total=len(LANGUAGE), exact=len(LANGUAGE) - len(missed),
                unknown_gold=sum(g is None for _, g in LANGUAGE),
                wrong_nonempty=wrong_execution, misses=missed)


def worlds(split):
    if split == "dev":
        start, groups, n = 281000, [(name,) for name in NEEDS], 12
    elif split == "test":
        start, groups, n = 282000, HELD_OUT, 20
    else:
        raise ValueError("invalid split")
    for i, needs in enumerate(groups):
        for j in range(n):
            seed = start + i * n + j
            salt = sha256(f"28:v1:{seed}".encode()).digest()
            primary = ("yes", "late", "no", "silent", "leave")[salt[0] % 5]
            secondary = ("yes", "late", "no", "silent")[salt[1] % 4]
            world = World(seed, cash=0 if salt[2] % 8 == 0 else FEE,
                          approved=salt[3] % 16 != 0, replies=(primary, secondary))
            yield dict(needs=list(needs), windows=4 + salt[4] % 6), world


def wilson(k, n):
    if not n:
        return None
    z, p = 1.96, k / n
    center = p + z**2 / (2 * n)
    half = z * sqrt(p * (1 - p) / n + z**2 / (4 * n**2))
    return [round(100 * x / (1 + z**2 / n), 2)
            for x in (max(0, center - half), min(1 + z**2 / n, center + half))]


def quantiles(rows, key):
    values = sorted(row[key] for row in rows)
    return [values[ceil(q * len(values)) - 1] for q in (0.5, 0.95)]


def evaluate(bridge, split):
    paired, origins, groups, mirrored = [], set(), {}, []
    fingerprint = sha256()
    for request, world in worlds(split):
        trials = {mode: run(bridge, request, world, mode) for mode in MODES}
        # Secondary witness only: fixed reversed preference, not a fourth
        # candidate selected per world. It cannot consult the future either.
        mirror = run(bridge, request, world, "graph", preferred=3)
        if mirror["false_success"] or mirror["double"] or mirror["errors"]:
            raise RuntimeError("invalid alternate-order witness")
        mirrored.append(mirror["outcome"] == "complete")
        if len({r["origin"] for r in [*trials.values(), mirror]}) != 1:
            raise RuntimeError("not a paired start")
        origin = trials["single"]["origin"]
        if origin in origins:
            raise RuntimeError("reused world")
        origins.add(origin)
        fingerprint.update(encode([world.seed, request, trials, mirror]).encode())
        for row in trials.values():
            row["target_partial"] = (row["outcome"] == "partial"
                                     and bool(set(request["needs"]) & row["proof"].keys()))
        paired.append(trials)
        label = "+".join(request["needs"])
        tally = groups.setdefault(label, [0] * len(MODES))
        for i, mode in enumerate(MODES):
            tally[i] += trials[mode]["outcome"] == "complete"

    def won(trial, mode):
        return trial[mode]["outcome"] == "complete"

    reachable = [any(won(t, m) for m in MODES) for t in paired]
    witnesses = sum(reachable)
    wider = sum(x or y for x, y in zip(reachable, mirrored, strict=True))
    result = dict(split=split, n=len(paired), paired_witnesses=witnesses,
                  alternate_witnesses=wider, mirror_successes=sum(mirrored),
                  confirmed_by_group=groups, fingerprint=fingerprint.hexdigest())
    for mode in MODES:
        rows = [t[mode] for t in paired]
        n = len(rows)
        complete = sum(r["outcome"] == "complete" for r in rows)
        partial = sum(r["outcome"] == "partial" for r in rows)
        issues = sum(bool(r["errors"]) for r in rows)
        result[mode] = dict(
            complete=complete, wilson95_pct=wilson(complete, n), partial=partial,
            stopped=n - complete - partial, false=sum(r["false_success"] for r in rows),
            missed=witnesses - complete, missed_including_alternate=wider - complete,
            target_partial=sum(r["target_partial"] for r in rows),
            double=sum(r["double"] for r in rows),
            bad_proofs=issues,
            stops=Counter(r["reason"] for r in rows if r["outcome"] != "complete"),
            unexplained=sum(not r["missing"] or not r["reason"] for r in rows
                            if r["outcome"] != "complete"),
            quantiles={k: quantiles(rows, k) for k in
                       ("steps", "minutes", "windows", "calls", "visited", "spent_minor")},
            total_visits=sum(r["visited"] for r in rows),
            total_fees=sum("fee" in r["proof"] for r in rows),
            wins_vs_queue=sum(won(t, mode) and not won(t, "queue") for t in paired),
            losses_vs_queue=sum(not won(t, mode) and won(t, "queue") for t in paired),
        )
    return result


def native(bridge):
    """Actual empty-plan decision through decompose; no Python labels as evidence."""
    results = []
    for text in ("post on social media about the city",
                 "заставить весь город внедрить идею немедленно"):
        j = Journal(bridge, 28001, FEE)
        row = j.act("native", 60, 1, text, [])
        action = row["event"]["actions"][0]
        post = row["state"]["post"]
        posted = bool(post and post["author"] == 1 and any(
            who == 1 and d["type"] == "post" and d["id"] == post["id"]
            for who, d in action["effects"]))
        results.append(dict(intent=text, seq=row["seq"], primitive=action["primitive"]["kind"],
                            ok=action["ok"], minutes=action["minutes"], calls=row["calls"],
                            effects=[d["type"] for _, d in action["effects"]],
                            posted=posted))
    return results


def examples(bridge):
    request = dict(needs=["fee", "notice", "release"], windows=7)
    cases = {}
    for first, second in (("yes", "yes"), ("no", "yes"), ("no", "no"),
                          ("late", "yes"), ("leave", "yes"), ("silent", "yes")):
        r = run(bridge, request, World(28028, replies=(first, second)), include_log=True)
        records = r.pop("records")
        r.pop("trace")
        r.pop("start")
        r["events"] = [[row["seq"], row["minute"], row["event"]["id"],
                        row["event"]["actions"][0]["primitive"]]
                       for row in records]
        cases[first + "/" + second] = r
    return dict(native=native(bridge), request=request, worlds=cases, language=language(),
                impossible=run(bridge, dict(needs=["adopted"], windows=6), World(28028)))
