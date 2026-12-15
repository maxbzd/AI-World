"""Repeat independent markets, pricing ablation, and causality audit."""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from random import Random
from statistics import fmean, median

from evidence import Verdict
from experiment import HERE, TUNE, count, signature, summarize, work
from ledger import DAY, Book, require
from practice import Method, profile
from worlds import DAYS, EXIT, INITIAL, STUDENT, WORKERS, run

ARMS = {
    "C": ("C", False, "history"),
    "A": ("A", True, "history"),
    "B": ("B", True, "history"),
    "B-private": ("B", False, "history"),
    "B-floor": ("B", True, "floor"),
}
BOOTSTRAPS = 4096


def audit_prefix(m, target):
    """Check actual online prefixes against later reconstructed profiles."""
    prefix = Book(INITIAL)
    checked = rejected = 0
    for row in m.journal:
        a = row["event"]["actions"][0]
        if a["primitive"]["op"] == "pay":
            for offset in (-1, 1):
                # Sum still balances; the accepted terms no longer match.
                wrong = deepcopy(row)
                debit, credit = wrong["event"]["actions"][0]["effects"]
                debit[1]["amount"] -= offset
                credit[1]["amount"] += offset
                cash = prefix.cash.copy()
                try:
                    prefix.apply(wrong)
                except ValueError as e:
                    require("cash effects differ" in str(e) and cash == prefix.cash,
                            "wrong rejection or partial posting")
                else:
                    raise ValueError("changed price accepted")
                rejected += 1
        prefix.apply(row)
        seq, day = row["seq"], row["at"] // DAY + 1
        for who in WORKERS:
            args = (m.evidence.paid_work, who, target, m.method, day, seq)
            require(profile(prefix, *args) == profile(m.book, *args), "future data leak")
            checked += 1
    require(prefix.cash == m.book.cash, "replay changed balances")
    return checked, rejected


def measure(m, target):
    stats = count(m, target)
    minutes = Counter(teaching=m.teaching_time.total())
    for d in m.book.deals.values():
        kind = "paid" if d.phase == "paid" else "failed" if d.accepted else "never_agreed"
        minutes[kind] += d.minutes
    require(minutes.total() == stats["minutes"], "lost or duplicate worker minutes")
    facts = Counter(m.evidence.paid_status(p) for p in m.book.paid)
    require(facts[Verdict.CONFLICT] == 0, "contradictory telemetry in unperturbed world")
    require(facts[Verdict.UNSEEN] == stats["unknown"], "conflicting measures")
    # Separate stages. One verified payment still need not be recurrence.
    accepted = []
    if m.lesson:
        for d in m.decisions:
            if d.get("worker") != STUDENT or d["day"] < EXIT or m.families[d["deal"]] != "target":
                continue
            take = m.book.deals[d["deal"]].accepted
            if take is not None and take > m.lesson.through:
                accepted.append(d)
    return (stats, minutes, {
        "post_exit_attempt": int(bool(accepted)),
        "post_exit_paid": int(any(d["result"] == "paid" for d in accepted)),
        "witnessed_payments": facts[Verdict.WITNESSED],
    })


def hourly(n, m):
    return 0.6 * n / m if m else None  # (60 min/h) / (100 minor/UAH)


def interval(deltas):
    if not deltas:
        return None
    n = len(deltas)
    rand = Random(2702)
    boot = sorted(fmean(deltas[rand.randrange(n)] for _ in deltas) for _ in range(BOOTSTRAPS))
    return [round(boot[int((BOOTSTRAPS - 1) * p)], 6) for p in (0.025, 0.975)]


def compare(left, right):
    a = [d[0] for d in left]
    b = [d[0] for d in right]
    pair = list(zip(a, b, strict=True))
    rates = [(hourly(x["income"], x["minutes"]), hourly(y["income"], y["minutes"]))
             for x, y in pair]
    deltas = [x - y for x, y in rates if x is not None and y is not None]
    return {
        "hourly_delta_mean": round(fmean(deltas), 6) if deltas else None,
        "hourly_ci": interval(deltas),
        "hourly_delta_min_med_max": [round(f(deltas), 6) for f in (min, median, max)]
        if deltas else None,
        "worlds_rate_defined": len(deltas),
        "hourly_more_equal_less": [sum(d > 0 for d in deltas), deltas.count(0),
                                   sum(d < 0 for d in deltas)],
        "transfer_gain_loss": [sum(x["transfer"] > y["transfer"] for x, y in pair),
                               sum(x["transfer"] < y["transfer"] for x, y in pair)],
        "paid_net": sum(x["paid"] - y["paid"] for x, y in pair),
    }


def describe(rows):
    stats, times, modes = zip(*rows)
    report = summarize(stats)
    total_time = sum(times, Counter())
    income, minutes = report["totals"]["income"], total_time.total()
    return {
        "trial": report["totals"],
        "transfers_ci": report["wilson"],
        "stages": dict(sum(map(Counter, modes), Counter())),
        "worker_minutes": dict(total_time),
        "hourly": round(hourly(income, minutes), 6) if minutes else None,
        "hourly_without_learning": round(hourly(income, minutes - total_time["teaching"]), 6)
        if minutes > total_time["teaching"] else None,
    }


def assess(target, seeds):
    rows = {name: [] for name in ARMS}
    audits = Counter()
    for seed in seeds:
        for name, (variant, access, price) in ARMS.items():
            args = {"access": access, "pricing": price}
            m = run(seed, target, Method(variant), **args)
            rows[name].append(measure(m, target))
            if name == "B-private":
                require(m.lesson is None, "inaccessible practice leaked")
            if name in ("B", "B-floor"):
                audit, rejects = audit_prefix(m, target)
                audits["prefix_profiles"] += audit
                audits["accounting_rejections"] += rejects
                for intervention in ({}, {"rename": True}, {"order": WORKERS[::-1]}):
                    require(signature(run(seed, target, Method(variant), **args, **intervention))
                            == signature(m), "non-deterministic comparison")
                    audits["reproduction"] += 1
    arms = {name: describe(sample) for name, sample in rows.items()}
    matched = {f"{x}–{y}": compare(rows[x], rows[y]) for x, y in
               (("B", "C"), ("B", "A"), ("B", "B-private"), ("B-floor", "B"))}
    ci = matched["B-floor–B"]["hourly_ci"]
    flat, old = arms["B-floor"]["trial"], arms["B"]["trial"]
    promotion = bool(ci and ci[0] > 0 and flat.get("transfer", 0) >= old.get("transfer", 0)
                     and flat["paid"] >= old["paid"]
                     and flat.get("false_stable", 0) <= old.get("false_stable", 0))
    return {"worlds": len(seeds), "first": seeds.start, "days": DAYS, "arms": arms,
            "matched": matched, "audits": dict(audits), "promote_floor": promotion}


def main():
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group()
    g.add_argument("--tune", action="store_true")
    g.add_argument("--reserve", action="store_true")
    p.add_argument("--check", type=Path)
    args = p.parse_args()
    if args.tune:
        result = assess(TUNE, range(16))
    else:
        start = 900 if args.reserve else 500
        target = work((HERE / "novel.txt").read_text(encoding="utf-8"))
        result = assess(target, range(start, start + 64))
    if args.check:
        require(result == json.loads(args.check.read_bytes()), "repeat series not reproduced")
        print("OK", args.check.name)
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
