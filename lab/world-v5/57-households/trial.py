"""Reproduce the trial locally. No model service or player saves; R6 writes only temporary databases."""
import argparse
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path

from audit import measure
from engine import DAY, END, World, activity, calendar, require
from planner import ADULTS, OFFSET, Evening, Ledger

HERE = Path(__file__).resolve().parent
SAMPLES = {"dev": range(57001, 57005), "test": range(57101, 57117),
           "extra": range(57331, 57335), "repro": (57316,),
           "dev2": range(57001, 57005), "test2": range(57201, 57217),
           "extra2": range(57341, 57345)}


def save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                    encoding="utf8")


def daily(w):
    return {i: {key: w.people[i][key] for key in ("job", "partner", "cash", "alive")}
            | {"work": w.people[i]["work"][0]} for i in ADULTS}


def projection(log):
    for seq, (at, e) in log.by_seq.items():
        if e["type"] == "action_resolved":
            for a in e["actions"]:
                prim = a["primitive"]
                yield dict(seq=seq, at=at, actor=e["id"], kind=activity(a), intent=e["intent"],
                           ok=a["ok"], who=prim.get("who") or prim.get("to"),
                           note=a["note"], minutes=a["minutes"], subject=prim.get("subject"),
                           gain=next((f["record"]["entry"]["change"] for i, f in a["effects"]
                                      if i == e["id"] and f["type"] == "life" and
                                      f["record"]["change"] == "session"), 0))
                at += a["minutes"]
        if e.get("cause") == "Встреча":
            pair = calendar(e["effects"])
            i, r = pair[0]
            yield dict(seq=seq, at=at, actor=i, who=r["other"], kind="meeting",
                       ok=r["attended"], minutes=90 if r["attended"] else 0, note=r["note"])


def play(binary, seed, arm, continuous=False, out=None, shared=False):
    ledger = Ledger()
    with World(binary, seed) as w:
        require(4 in w.people[2]["parents"] and 2 in w.people[8]["parents"]
                and not w.people[7]["bonds"], "wrong initial roster")
        start = w.log.sha.hexdigest()
        initial = w.send("digest")
        names = {i: p["name"] for i, p in w.people.items()}
        interests = {i: p["interest"] for i, p in w.people.items()}
        days = [daily(w)]
        for day in range(60):
            w.advance(day * DAY + OFFSET)
            Evening(w, ledger, "C" if arm == "X" else arm, shared and arm != "X").run()
            w.advance((day + 1) * DAY)
            days.append(daily(w))
            if day == 29 and not continuous:
                w.send("reopen")
        require(w.at == END, "incomplete world")
        digest = w.send("digest" if continuous else "reopen")
        metrics, per = measure(w, ledger, interests)
        actions = list(projection(w.log))
        if out:
            save(out / f"{seed}-{arm}.json",
                 dict(actions=actions, tasks=[asdict(t) for t in ledger.book.values()],
                      people=names, days=days, invitations=ledger.meetings))
        row = dict(seed=seed, arm=arm, initial=initial, start=start, end=digest,
                   journal=w.log.sha.hexdigest(), metrics=metrics, people=per)
        return row, examples(seed, days, actions, ledger)


def examples(seed, days, actions, ledger):
    stories = {}
    for first in range(0, 54, 7):
        def week(i):
            return [a for a in actions if first <= a["at"] // DAY < first + 7
                    and a["actor"] == i and a["ok"]]

        def practice(i, subject):
            return [a for a in week(i) if a["kind"] == "practice" and a["subject"] == subject]

        def show(i, events, title):
            return dict(title=title, seed=seed, person=i, first=first,
                        shifts=[v[i]["work"] for v in days[first:first + 7]], events=events)

        # Inspect all seven transitions, not merely the two endpoint job snapshots.
        case = [p[1] for p in days[first:first + 8]]
        if ("quiet" not in stories and len(practice(1, "drawing")) >= 2
                and any(a["gain"] > .01 for a in practice(1, "drawing"))
                and all(p["job"] == case[0]["job"] and not p["job"][-1]
                        and not p["partner"] and p["alive"] for p in case)
                and all(a["kind"] in ("practice", "walk", "chores", "message", "invite",
                                      "relax", "sleep", "series", "socialize", "exercise")
                        for a in week(1))):
            stories["quiet"] = show(1, week(1), "Саша · семь дней без смены работы")
        if ("music" not in stories and len(practice(3, "music")) >= 2
                and any(v[3]["work"] == 660 for v in days[first:first + 7])
                and all(v[3]["job"][1] and v[3]["job"][1]["schedule"] == "shifts"
                        for v in days[first:first + 8])):
            events = [a for a in week(3) if a in practice(3, "music") or a["kind"] == "walk"]
            stories["music"] = show(3, events, "Валя · репетиции между сменами")
    for task in ledger.book.values():
        if (task.kind == "care" and task.status == "thanked"
                and days[task.day][2]["partner"] != 4):
            seq = {s for _, _, s in task.steps if s}
            stories["care"] = dict(title="Женя · ужин для старшего родственника", seed=seed,
                                   person=2, first=task.day, shifts=[days[task.day][2]["work"]],
                                   events=[a for a in actions if a["seq"] in seq])
            break
    return stories


def totals(rows, arm):
    tally = Counter()
    for row in rows:
        if row["arm"] == arm:
            maxima = {k: max(tally[k], row["metrics"][k]) for k in ("peak_week", "max_load")}
            tally.update(row["metrics"])
            for key, value in maxima.items():
                tally[key] = value
    return tally


def select(rows):
    def priority(arm):
        m = totals(rows, arm)
        return (bool(m["clash"] or m["potential_double"]), m["due"] - m["completed"],
                max(r["metrics"]["max_load"] for r in rows if r["arm"] == arm),
                m["lab_minutes"], arm)
    return min("CD", key=priority)


def compare(rows, arm):
    b, m = (totals(rows, a) for a in ("B", arm))
    by_key = {(r["seed"], r["arm"]): r["metrics"] for r in rows}
    changes = [r["metrics"]["completed"] - by_key[r["seed"], "B"]["completed"]
               for r in rows if r["arm"] == arm]
    wins = sum(n > 0 for n in changes)
    gates = {"no_overlap": m["clash"] == m["potential_double"] == 0,
             "refusal": m["declined"] > 0,
             "promises": m["accepted"] > 0 and 4 * m["done"] >= 3 * m["accepted"],
             "paired": len(changes) == 16 and wins >= 12,
             "rest": 10 * m["rest"] >= 9 * b["rest"],
             "hobby": 10 * m["hobby"] >= 9 * b["hobby"],
             "solo": m["solo1"] >= 12}
    if any(r["arm"] == "X" for r in rows):
        gates["meetings"] = (10 * m["met"] >= 9 * totals(rows, "A")["met"]
                             and m["met"] > totals(rows, "X")["met"])
    return dict(wins=wins, change=changes, gates=gates)


def run(binary, sample, out, continuous=False, selected=None):
    out.mkdir(parents=True, exist_ok=False)
    logs = out / "logs"
    logs.mkdir()
    rows = []
    shared = sample.endswith("2")
    arms = "A" if sample == "repro" else ("ABCDX" if shared else "ABCD")
    stories = {a: {} for a in arms}
    for seed in SAMPLES[sample]:
        for arm in arms:
            row, found = play(binary, seed, arm, continuous, logs, shared)
            rows.append(row)
            for k, v in found.items():
                stories[arm].setdefault(k, v)
        require(len({(r["initial"], r["start"]) for r in rows if r["seed"] == seed}) == 1,
                "unequal starts")
        print(seed, {a: r["metrics"]["completed"] for a, r in zip(arms, rows[-len(arms):])},
              flush=True)
    save(out / "rows.json", rows)
    if sample == "repro":
        print("Parent/child couple events:", rows[0]["metrics"]["kin_pair"])
        return
    arm = select(rows) if sample.startswith("dev") else selected
    require(arm in ("C", "D"), "select on development first")
    report = dict(sample=sample, n=len(SAMPLES[sample]), selected=arm,
                  totals={a: totals(rows, a) for a in arms},
                  comparison=compare(rows, arm), stories=stories[arm])
    save(out / "summary.json", report)
    print("Choice:", arm, report["comparison"])
    for a, metrics in report["totals"].items():
        print(a, dict(metrics))
    from screen import render
    (out / "index.html").write_text(render(report, rows), encoding="utf8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=HERE / "target/release/households57")
    p.add_argument("--sample", choices=SAMPLES, default="dev")
    p.add_argument("--out", type=Path)
    p.add_argument("--selected", choices=["C", "D"])
    p.add_argument("--continuous", action="store_true")
    args = p.parse_args()
    if args.sample.startswith(("test", "extra")) and args.selected is None:
        p.error("specify --selected C or D as determined on dev")
    run(args.binary, args.sample, args.out or HERE / "out" / args.sample,
        args.continuous, args.selected)
