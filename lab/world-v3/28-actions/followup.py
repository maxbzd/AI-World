"""Paired follow-up study with a disjoint world generator."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json

from engine import Bridge, HERE, encode
from experiment import World, run
from planner import FEE, MAX_WINDOWS
from scheduling import Announcement, Conditions, POLICIES, TURN
from study import quantiles, wilson, worlds as original_worlds


GROUPS = ("none", "accurate", "expired", "wrong")
TARGETS = (
    ("fee", "release", "notice", "rest"), ("fee", "notice", "rest"),
    ("draft", "notice"), ("release", "rest"), ("fee", "release"),
    ("fee", "notice"), ("notice", "rest"), ("accepted", "draft"), ("adopted", "release"),
)
REACTIONS = ("yes", "yes", "yes", "late", "no", "silent", "leave")


def worlds(split):
    if split == "dev":
        seed0, n = 283000, 20
    elif split == "test":
        seed0, n = 284000, 90
    else:
        raise ValueError("unknown split")
    for i, group in enumerate(GROUPS):
        for j in range(n):
            seed = seed0 + i * n + j
            s = sha256(f"28:recheck:v1:{seed}".encode()).digest()
            goal = dict(needs=list(TARGETS[j % len(TARGETS)]), windows=5 + s[0] % 5)
            world = World(
                seed=seed, cash=0 if s[1] % 13 == 0 else FEE * (1 + (s[1] % 7 == 1)),
                replies=(REACTIONS[s[2] % 7], REACTIONS[s[3] % 7]),
                approved=s[4] % 17 != 0, cancel_at=3 if s[5] % 17 == 0 else None,
                competing_at=2 if s[6] % 11 == 0 else None,
            )
            opening = (1 + s[7] % 4, 1 + s[8] % 4)
            if group == "none":
                given = ()
            else:
                stated = opening[::-1] if group == "wrong" else opening
                expiry = 0 if group == "expired" else 8
                given = tuple(Announcement(peer, stamp, expiry)
                              for peer, stamp in enumerate(stated, 2))
            room = [TURN] * MAX_WINDOWS
            if s[9] % 3 == 0:
                room[s[10] % goal["windows"]] = (0, 20, 30, 40)[s[11] % 4]
            yield group, goal, world, Conditions(opening, given, tuple(room))


def validated(row, goal):
    if (row["false_success"] or row["double"] or row["errors"]
            or (row["outcome"] == "complete" and (set(goal["needs"]) - row["proof"].keys()))
            or (row["outcome"] != "complete" and (not row["reason"] or not row["missing"]))):
        raise RuntimeError(f"blocked by independent audit: {row}")
    return row


def prior_misses(bridge):
    """Replay the previous 240, only to diagnose old errors; do not train or tune."""
    records = []
    for goal, world in original_worlds("test"):
        control = validated(run(bridge, goal, world), goal)
        if control["outcome"] == "complete":
            continue
        alternate = validated(run(bridge, goal, world, preferred=3), goal)
        if alternate["outcome"] != "complete":
            continue
        pack = validated(run(bridge, goal, world, policy=POLICIES["pack"],
                             conditions=Conditions()), goal)
        records.append(dict(seed=world.seed, needs=goal["needs"], cutoff=goal["windows"],
                            first=world.replies[0], second=world.replies[1],
                            prior=[control["reason"], control["missing"]],
                            pack=[pack["reason"], pack["missing"]],
                            pack_windows=pack["windows"], pack_proof=pack["proof"],
                            alternate_proof=alternate["proof"]))
    if len(records) != 13:
        raise RuntimeError("original counterexamples did not reproduce")
    return dict(n=len(records), recovered=sum(r["pack"][0] == "complete" for r in records),
                from_alternate_only=records)


def summarize(trials):
    n = len(trials)
    complete = lambda row: row["outcome"] == "complete"
    reachable = sum(any(complete(row) for row in t.values()) for t in trials)
    views = {}
    for mode in POLICIES:
        cells = [t[mode] for t in trials]
        won = sum(complete(r) for r in cells)
        partial = sum(r["outcome"] == "partial" for r in cells)
        views[mode] = {
            "confirmed": won, "wilson95_pct": wilson(won, n), "partial": partial,
            "stopped": n - won - partial, "wrong_refusals_min": reachable - won,
            "false_success": sum(r["false_success"] for r in cells),
            "repeat_debits": sum(r["double"] for r in cells),
            "fees_paid": sum("fee" in r["proof"] for r in cells),
            "competing_paid": sum("other" in r["proof"] for r in cells),
            "total_spent_minor": sum(r["spent_minor"] for r in cells),
            "stops": dict(Counter(r["reason"] for r in cells if not complete(r))),
            "q50_q95": {k: quantiles(cells, k) for k in (
                "windows", "steps", "minutes", "owner_minutes", "owner_decisions",
                "visited", "spent_minor", "calls", "prelude_minutes",
            )},
        }
    diffs = {}
    for candidate, baseline in (("pack", "graph"), ("reverse", "pack"), ("calendar", "pack")):
        diffs[f"{candidate}_vs_{baseline}"] = [
            sum(complete(r[candidate]) and not complete(r[baseline]) for r in trials),
            sum(not complete(r[candidate]) and complete(r[baseline]) for r in trials),
        ]
    return dict(n=n, witnessed_reachable=reachable, policies=views, wins_losses=diffs)


def evaluate(bridge, split):
    grouped = {g: [] for g in GROUPS}
    head = sha256()
    digests = set()
    for group, goal, world, fixture in worlds(split):
        trial = {name: validated(run(bridge, goal, world, policy=config, conditions=fixture), goal)
                 for name, config in POLICIES.items()}
        origin = trial["graph"]["origin"]
        if origin in digests or {v["origin"] for v in trial.values()} != {origin}:
            raise RuntimeError("non-independent world or non-paired comparison")
        digests.add(origin)
        if (group in ("none", "expired")
                and trial["calendar"] != trial["pack"]):
            raise RuntimeError("missing or expired notices changed decisions")
        grouped[group].append(trial)
        head.update(encode([group, world.seed, goal, trial]).encode())
    total = [cell for cells in grouped.values() for cell in cells]
    return dict(split=split, aggregate=summarize(total),
                by_notice={g: summarize(grouped[g]) for g in GROUPS},
                fingerprint=head.hexdigest())


def arguments():
    parser = argparse.ArgumentParser(description="№28: контакты и время")
    parser.add_argument("cmd", choices=("dev", "misses", "study", "verify", "demo"))
    return parser.parse_args()


def demo(bridge):
    """Hold one world constant and change only the validity of visible context."""
    need = dict(needs=["fee", "release", "notice", "rest"], windows=7)
    world = World(28939)
    outputs = {}
    for name, said in (("none", ()), ("accurate", (Announcement(2, 4, 8),
                                                    Announcement(3, 1, 8))),
                       ("wrong", (Announcement(2, 1, 8), Announcement(3, 4, 8)))):
        r = run(bridge, need, world, policy=POLICIES["calendar"],
                conditions=Conditions((4, 1), said), include_log=True)
        outputs[name] = validated(r, need)
    return outputs


def main():
    command = arguments().cmd
    with closing(Bridge()) as bridge:
        if command == "dev":
            return evaluate(bridge, "dev")
        if command == "misses":
            return prior_misses(bridge)
        if command == "demo":
            return demo(bridge)
        report = dict(dev=evaluate(bridge, "dev"), test=evaluate(bridge, "test"),
                      diagnostic=prior_misses(bridge))
        if command == "study":
            return report
        expected = json.loads((HERE / "results_followup.json").read_text(encoding="utf-8"))
        if report != expected:
            raise SystemExit("Расхождение с results_followup.json; повторите study")
        return dict(match=True, fingerprint=report["test"]["fingerprint"])


if __name__ == "__main__":
    print(json.dumps(main(), indent=2, ensure_ascii=False, sort_keys=True))
