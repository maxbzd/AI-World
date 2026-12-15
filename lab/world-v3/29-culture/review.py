"""Independent window counts and matched reruns of the concrete transmission trace."""
import argparse
import json
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from time import perf_counter, process_time

from audit import audit
from culture import FORK, WEEKS, Change, make_world, run
from measures import compare, wilson
from study import FINAL


FRESH = range(29301, 29557)
RESULTS = Path(__file__).with_name("causality.json")
BLOCKS = (range(13, 17), range(17, 21), range(21, 25))


def keeper_rows(log, focus):
    """SQL reconstruction from executed events only, independent of measures.continuation."""
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE actual (week INTEGER, who INTEGER, form TEXT, kind TEXT,"
                   " from_week INTEGER, sender INTEGER, PRIMARY KEY (week, who))")
        db.executemany("INSERT INTO actual VALUES (?, ?, ?, ?, ?, ?)", (
            (*e.id, e.form, e.kind, *(e.parent or (None, None)))
            for d in log if (e := d.session) and focus.root and e.root == focus.root
            and e.id[1] != focus.root[1]))
        windows = db.execute("""
            WITH w AS (
                SELECT who, (week - 13) / 4 AS block, form
                FROM actual WHERE week BETWEEN 13 AND 24 AND kind IN ('repeat', 'revive')
            ), keepers AS (SELECT who FROM w GROUP BY who HAVING COUNT(DISTINCT block) >= 2)
            SELECT who, block, form FROM w JOIN keepers USING(who)
            GROUP BY who, block, form ORDER BY who, block, form
        """)
        result = {}
        for who, block, form in windows:
            result.setdefault(who, {}).setdefault(block, set()).add(form)
        origins = db.execute("SELECT who, week, from_week, sender FROM actual "
                             "WHERE kind = 'learn' ORDER BY who")
        got = {}
        for who, first, when, sender in origins:
            if who in got or when != first - 1 or not sender:
                raise ValueError("not a single previous learning event")
            got[who] = first, (when, sender)
        if set(result) - set(got):
            raise ValueError("a non-author continued without a provenance event")
        return {who: (got[who], windows) for who, windows in result.items()}


def embargo(world, stop, quiet_subject):
    change = Change(quiet_subject=quiet_subject)
    prefix_log = []
    prefix = run(world, "trust", FORK, change=change, observe=prefix_log.append)
    after = replace(stop, quiet_subject=quiet_subject)
    run(world, "trust", start=prefix, change=after, observe=prefix_log.append)
    audit(world, prefix_log, "trust", change=after, pre_fork=change)
    return prefix_log


def one_receipt(world, actual, stop, who, first_week, show, topic):
    before = []
    change = Change(block=(show, who))
    prefix = run(world, "trust", FORK, change=change, observe=before.append)
    run(world, "trust", start=prefix, change=replace(stop, block=change.block),
        observe=before.append)
    for real, alt in zip(actual, before, strict=True):
        if real.id[0] < first_week or (real.id[0] == first_week and real.id[1] != who):
            if real != alt:
                raise ValueError("blocking one receipt changed a prior or unrelated decision")
        elif real.id == (first_week, who):
            if (show not in real.seen or tuple(k for k in real.seen if k != show) != alt.seen
                    or (alt.session and alt.session.subject == topic)):
                raise ValueError("blocked the wrong receipt or it did not cause the first trial")
    return before


def route(event, root):
    if event is None:
        return "no_trial"
    if event.kind == "start":
        return "own_start"
    if event.kind == "unclear":
        return "unclear_origin"
    if event.kind == "learn":
        return "other_route_same_line" if event.root == root else "other_line"
    raise ValueError("first observed session cannot be a repeat")


def classify(log, who, root, topic, windows):
    alternative = [e for d in log if (e := d.session) and e.id[1] == who and e.subject == topic]
    first = alternative[0] if alternative else None
    categories = {}
    for block, reference_forms in windows.items():
        forms = {e.form for e in alternative if e.id[0] in BLOCKS[block]}
        categories[block] = ("no_execution" if not forms else
                             "same_form" if forms & reference_forms else "other_form")
    return route(first, root), (first.id[0] if first else None), categories


def score(differences):
    windows = [set(k for k, v in counts.items() if v == "no_execution")
               for counts in differences]
    eligible = [p for p in windows if len(p) >= 2]
    return len(eligible), int(len(eligible) >= 2 and set.union(*eligible) == {0, 1, 2})


def tally(agg, label, case, first, week, categories):
    agg[f"{label}_{case}"] += 1
    if first is not None:
        tag = "later" if first > week else "earlier" if first < week else "same_week"
        agg[f"{label}_{tag}"] += 1
    for outcome in categories.values():
        agg[f"{label}_windows_{outcome}"] += 1


def evaluate(seeds):
    counts = Counter()
    # Cases with zero occurrences still have explicit denominators and intervals.
    for tag in ("original", "one_receipt", "subject_channel"):
        counts[f"{tag}_keepers"] = counts[f"{tag}_worlds"] = 0
    for seed in seeds:
        world = make_world(seed)
        _, focus, log = next(r for r in compare(world, "trust") if r[0] == "stop")
        stop = Change(stop=(focus.root[1], focus.subject) if focus.root else None)
        audit(world, log, "trust", change=stop)
        people = keeper_rows(log, focus)
        counts["original_worlds"] += int(len(people) >= 2 and set.union(*(
            set(windows) for _, windows in people.values())) == {0, 1, 2})
        counts["original_keepers"] += len(people)
        if not people:
            continue
        joint = embargo(world, stop, focus.subject)
        counts["joint_reruns"] += 1
        local_results, joint_results = [], []
        for who, ((week, show), windows) in people.items():
            single = one_receipt(world, log, stop, who, week, show, focus.subject)
            for label, alt, results in [
                ("one_receipt", single, local_results),
                ("subject_channel", joint, joint_results),
            ]:
                case, first, cats = classify(alt, who, focus.root, focus.subject, windows)
                tally(counts, label, case, first, week, cats)
                results.append(cats)
        for label, profiles in (("one_receipt", local_results), ("subject_channel", joint_results)):
            keepers, stable = score(profiles)
            counts[f"{label}_keepers"] += keepers
            counts[f"{label}_worlds"] += stable
    comparisons = {tag: wilson(counts[f"{tag}_worlds"], len(seeds))
                   for tag in ("original", "one_receipt", "subject_channel")}
    return {"seeds": [seeds.start, seeds.stop - 1], "worlds": len(seeds), "weeks": WEEKS,
            "counts": dict(counts), "worlds95": comparisons}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("series", choices=("original", "fresh"))
    p.add_argument("--verify", action="store_true", help="also check the checked-in aggregate")
    opt = p.parse_args()
    start = perf_counter()
    cpu = process_time()
    result = evaluate(FINAL if opt.series == "original" else FRESH)
    if opt.series == "original":
        from study import RESULTS as ORIGINAL
        frozen = json.loads(ORIGINAL.read_text(encoding="utf-8"))
        checks = result["counts"]
        if (checks["original_worlds"] != frozen["totals"]["trust.stop"]["stable"]
                or checks["original_keepers"] != frozen["sensitivity"]["tested"]
                or checks["one_receipt_keepers"] != frozen["sensitivity"]["distinct"]
                or checks["one_receipt_worlds"] != frozen["sensitivity"]["strong"]):
            raise SystemExit("independent calculation differs from the original")
    if opt.verify:
        if result != json.loads(RESULTS.read_text(encoding="utf-8"))[opt.series]:
            raise SystemExit("ERROR: receipt and window counts differ")
        print("OK", opt.series, result["worlds"], "worlds",
              result["counts"]["one_receipt_worlds"], "strict survivors")
    else:
        print(json.dumps(result, sort_keys=True, indent=2))
    print(f"cpu={process_time() - cpu:.2f}s wall={perf_counter() - start:.2f}s", file=sys.stderr)


if __name__ == "__main__":
    main()
