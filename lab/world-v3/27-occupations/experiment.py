"""Freeze before --evaluate. No random sampling, cherry-picking or remote APIs."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from math import sqrt
from pathlib import Path
from statistics import median

from evidence import Verdict
from ledger import DAY, require
from practice import Method, Work, distinct_demand
from worlds import DAYS, STUDENT, WORKERS, run

HERE = Path(__file__).resolve().parent
TUNE = Work("read-after-shift", "panel", frozenset({"plot", "layout"}),
            frozenset({"navigation", "design"}), "resident")
VARIANTS = {
    "C": (Method("C"), True),
    "A": (Method("A"), True),
    "B": (Method(), True),
    "private": (Method(), False),
    "5/8": (Method(threshold=5), True),
    "7/8": (Method(threshold=7), True),
    "2days": (Method(days=2), True),
    "4days": (Method(days=4), True),
}


def work(text):
    need, result, ops, skills, audience = text.split()
    return Work(need, result, frozenset(ops.split("+")), frozenset(skills.split("+")), audience)


def table(name):
    with (HERE / name).open(encoding="utf-8") as f:
        rows = list(csv.reader(f, delimiter="\t"))[1:]
    require(len(set(r[0] for r in rows)) == len(rows), "repeated pair")
    return {key: fields for key, *fields in rows}


def blind_panel():
    labels = table("blind.tsv")
    cases = table("panel.tsv")
    require(labels.keys() == cases.keys(), "incomplete evaluation")
    result = {}
    for name in ("A", "B", "5/8", "7/8"):
        method, _ = VARIANTS[name]
        groups = defaultdict(str)
        for key, pair in cases.items():
            truth = labels[key][0]
            same = method.matches(*map(work, pair))
            group = {"1": ("split", "same"), "0": ("different", "merge"),
                     "?": ("unclear_split", "unclear_merge")}[truth][same]
            groups[group] += key
        result[name] = dict(groups)
    return result


def count(market, target):
    paid = market.book.paid
    methods = market.method
    seen = defaultdict(set)
    by_worker = Counter()
    metrics = Counter(requests=len(market.decisions), events=len(market.journal),
                      accepted=sum(d.accepted is not None for d in market.book.deals.values()),
                      paid=len(paid), income=sum(market.book.cash[w] for w in WORKERS),
                      minutes=sum(d.minutes for d in market.book.deals.values())
                      + sum(market.teaching_time.values()), studied=int(bool(market.lesson)))
    for p in paid:
        d = p.contract
        buyers = seen[d.worker, market.families[p.deal]]
        metrics["cross"] += bool(buyers - {d.buyer})
        metrics["return"] += d.buyer in buyers
        buyers.add(d.buyer)
        by_worker[d.worker] += 1
        metrics["unknown"] += market.evidence.paid_status(p) != Verdict.WITNESSED
    metrics["top"] = max(by_worker.values(), default=0)

    # Hidden families are read ONLY here, after decisions. Do not credit a
    # transfer supported by unrelated orders that the model happened to merge.
    def supported(records, family):
        return distinct_demand([p for p in records if market.families[p.deal] == family],
                               methods.days)

    lookup = {p.seq: p for p in paid}
    for choice in market.decisions:
        if choice.get("stable"):
            metrics["stable"] += 1
            family = market.families[choice["deal"]]
            if not supported([lookup[i] for i in choice["sources"]], family):
                metrics["false_stable"] += 1
    h = market.history(STUDENT, target, DAYS)
    lesson = market.lesson
    if lesson:
        genuine = supported(lesson.source.records, "target")
        metrics["bad_source"] = int(not genuine)
        own = [p for p in h.records if p.contract.accepted > lesson.through]
        metrics["transfer"] = int(genuine and supported(own, "target"))
    return metrics


def ratio(n, d):
    return round(n / d, 5) if d else None


def summarize(rows):
    totals = sum(rows, Counter())
    n = len(rows)
    p = totals["transfer"] / n
    z = 1.96
    centre = p + z**2 / (2 * n)
    radius = z * sqrt((p * (1 - p) + z**2 / (4 * n)) / n)
    ci = [round((centre + sign * radius) / (1 + z**2 / n), 4) for sign in (-1, 1)]
    spread = {}
    for col, den in (("cross", "paid"), ("return", "paid"), ("paid", "accepted"),
                     ("paid", "requests"), ("income", "minutes"), ("top", "paid")):
        k = 60 if col == "income" else 1
        values = [k * r[col] / r[den] for r in rows if r[den]]
        spread[f"{col}/{den}"] = {
            "defined": len(values),
            "min_med_max": [round(f(values), 5) for f in (min, median, max)] if values else None,
            "pooled": ratio(k * totals[col], totals[den]),
        }
    return {"worlds": n, "totals": dict(totals), "transfer": totals["transfer"],
            "false_stable": totals["false_stable"], "wilson": ci, "rates": spread}


def signature(m):
    return (m.decisions, m.journal, m.lesson, m.evidence, m.book.cash,
            m.teaching_time, m.families, m.other)


def study(target, seeds):
    rows = defaultdict(list)
    examples = {}
    for seed in seeds:
        for name, (method, access) in VARIANTS.items():
            m = run(seed, target, method, access=access)
            r = count(m, target)
            rows[name].append(r)
            if name == "B":
                for change in ({}, {"rename": True}, {"order": WORKERS[::-1]}):
                    require(signature(m) == signature(run(seed, target, method, **change)),
                            f"unstable {seed}: {change}")
                examples.setdefault("success" if r["transfer"] else "failure", seed)
            if not access:
                require(not m.lesson and not r["transfer"], "private source leaked")
    summary = {name: summarize(sample) for name, sample in rows.items()}
    b = rows["B"]
    paired = {}
    for name in ("C", "A", "private"):
        deltas = [r["paid"] - base["paid"] for r, base in zip(b, rows[name], strict=True)]
        paired[name] = {"more": sum(d > 0 for d in deltas), "same": deltas.count(0),
                        "less": sum(d < 0 for d in deltas), "net": sum(deltas)}
    return {"summary": summary, "B_vs": paired, "examples": examples}


def trace(seed, target):
    m = run(seed, target)
    record = {"seed": seed, "days": m.decisions, "ending_minor": m.book.cash,
              "student_paid_sources": m.history(STUDENT, target, DAYS).sources,
              "metrics": count(m, target)}
    record["receipts"] = [
        {"pay": p.seq, "day": p.at // DAY, "deal": p.deal, "fee": p.contract.fee,
         "minutes": p.contract.minutes, "family_for_audit": m.families[p.deal],
         "observed": m.evidence.paid_status(p) == Verdict.WITNESSED}
        for p in m.book.paid
    ]
    if m.lesson:
        lesson = m.lesson
        record["lesson"] = {"day": lesson.day, "teacher": lesson.source.worker,
                            "observations": lesson.source.sources,
                            "teacher_minutes": lesson.source.minutes,
                            "median_fee": lesson.source.usual_fee,
                            "cost_minutes": sum(m.teaching_time.values())}
    return record


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--evaluate", type=Path, help="one novel Work description")
    parser.add_argument("--trace", type=int, help="inspect a single world")
    parser.add_argument("--check", type=Path, help="compare JSON to published evidence")
    parser.add_argument("--start", type=int, choices=(100, 500, 900), default=100)
    args = parser.parse_args()
    target = work(args.evaluate.read_text(encoding="utf-8")) if args.evaluate else TUNE
    if args.trace is not None:
        result = trace(args.trace, target)
    elif args.evaluate:
        result = study(target, range(args.start, args.start + 64))
        result.update(panel=blind_panel(), first=args.start)
    else:
        result = study(target, range(16))
    text = json.dumps(result, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    if args.check:
        require(json.loads(text) == json.loads(args.check.read_bytes()), "evidence changed")
        print("OK", args.check.name)
    else:
        print(text)


if __name__ == "__main__":
    main()
