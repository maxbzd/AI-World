"""Two explicit phases: train/validate/freeze, then evaluate a locked candidate."""
import argparse
from collections import Counter
from dataclasses import dataclass
import json
import os
from pathlib import Path
import time

for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[key] = "1"

import numpy as np

from adviser import (ACTIONS, CANDIDATES, COLUMNS, FEATURES, GOALS, HYBRID, advise,
                     baselines, choose, encode, load, load_v2, read, scores, simple_rule, unpack)
from sample import HERE, PLAN, checksum, splits


def save(path, x):
    with path.open("x", encoding="utf8", newline="\n") as f:
        print(json.dumps(x, ensure_ascii=False, allow_nan=False, indent=2), file=f)


@dataclass
class Trial:
    raw: dict
    normal: int
    view: object
    gross: np.ndarray   # action, week, goal, relative to the same world's pause
    net: np.ndarray
    declined: np.ndarray
    alive: np.ndarray

    def regret(self, choices):
        # Advanced indexing: one different action for each goal.
        return self.net.max(axis=0) - self.net[choices, :, np.arange(len(GOALS))].T


def decode(row):
    normal, v = encode(row["input"])
    valid = v.menu.allowed[0]
    if (set(row["outcomes"]) != set(np.array(ACTIONS)[valid])
            or not row["start"] <= row["at"] < row["start"] + 1440
            or v.menu.minutes.max() > row["start"] + 1440 - row["at"]):
        raise ValueError("Mismatched branches or double-spent slot")
    levels = np.zeros((len(ACTIONS), len(PLAN["weeks"]), len(GOALS)))
    declined = np.zeros(len(ACTIONS), dtype=bool)
    alive = np.zeros(levels.shape[:2], dtype=bool)
    for name, outcome in row["outcomes"].items():
        j = ACTIONS.index(name)
        y = np.asarray(outcome["levels"])
        lives = np.asarray(outcome["alive"])
        refusal = outcome["declined"]
        if (y.shape != levels.shape[1:] or y.dtype.kind not in "ifu" or not np.isfinite(y).all()
                or lives.shape != alive.shape[1:] or lives.dtype.kind != "b"
                or (lives[1:] & ~lives[:-1]).any()
                or type(refusal) is not bool or (refusal and name != "invite")):
            raise ValueError("Invalid results")
        levels[j], declined[j], alive[j] = y, refusal, lives
    gross = levels - levels[0]
    cost = v.menu.minutes[0] / 600 + v.menu.price[0] / 120000
    net = gross - cost[:, None, None]
    net[~valid] = -np.inf
    return Trial(row, normal, v, gross, net, declined, alive)


def dataset(directory, name, seen):
    path = directory / (name + ".jsonl")
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    if [(r["people"], r["seed"]) for r in rows] != splits(PLAN["seeds"])[name]:
        raise ValueError("Wrong, duplicate or missing source world")
    for row in rows:
        if row["initial"] in seen or row["pack"] != "72b2483360f80273":
            raise ValueError("Repeated state or wrong pack")
        seen.add(row["initial"])
    return [decode(row) for row in rows]


def fit(worlds, name):
    """One observation per world and available action. No IDs, fork results or goals in X."""
    penalty = None if name == "mean" else float(name.split("-")[1])
    data = dict(version=PLAN["version"], name=name, actions=ACTIONS, goals=GOALS, features=FEATURES,
                n=[], mu=[], scale=[], bias=[], coef=[], se=[])
    d, g = len(FEATURES), len(GOALS)
    for a in range(len(ACTIONS)):
        rows = [w for w in worlds if w.view.menu.allowed[0, a]]
        data["n"].append(len(rows))
        mu, scale, bias, coef, se = np.zeros(d), np.ones(d), np.zeros(g), np.zeros((d, g)), np.zeros(g)
        if len(rows) >= PLAN["minimum_support"]:
            x = np.stack([w.view.x[0, a, COLUMNS] for w in rows])
            y = np.stack([w.gross[a].mean(axis=0) for w in rows])
            mu, scale, bias = x.mean(axis=0), x.std(axis=0).clip(min=.1), y.mean(axis=0)
            z = (x - mu) / scale
            if penalty is not None:
                coef = np.linalg.solve(z.T @ z + penalty*np.eye(d), z.T @ (y - bias))
            se = y.std(axis=0, ddof=1) / np.sqrt(len(rows))
        for key, value in zip(("mu", "scale", "bias", "coef", "se"),
                              (mu, scale, bias, coef, se), strict=True):
            data[key].append(value.tolist())
    return data


def decisions(world, model):
    advice = choose(model, world.normal, world.view)
    actions = np.array([world.normal if name is None else ACTIONS.index(name)
                        for name, _ in advice])
    return actions, [reason for _, reason in advice]


def train(directory, out):
    seen = set()
    train_rows, val = [dataset(directory, name, seen) for name in ("train", "validation")]
    curves, weights = {}, {}
    for name in CANDIDATES:
        candidate = weights[name] = fit(train_rows, name)
        model = unpack(candidate)
        choices = [decisions(w, model)[0] for w in val]
        r = np.stack([w.regret(c) for w, c in zip(val, choices, strict=True)])
        curves[name] = dict(regret=float(r.mean()), by_goal=r.mean(axis=(0, 1)).tolist(),
                            changed=float(np.mean(np.array(choices) != np.array([w.normal for w in val])[:, None])))
    selected = min(curves, key=lambda k: curves[k]["regret"])
    out.mkdir(parents=True, exist_ok=False)
    save(out / "weights.json", weights[selected])
    seal = dict(choices=curves, selected=selected, weights=checksum(out / "weights.json"),
                hybrid=checksum(HYBRID), protocol=checksum(HERE / "protocol.json"),
                data={k: checksum(directory / (k + ".jsonl")) for k in ("train", "validation")})
    save(out / "seal.json", seal)
    model = load(out)
    fixtures = []
    for w in val[:3]:
        ctx = w.raw["input"]
        advice = [advise(model, ctx, g) for g in GOALS]
        if advice != choose(unpack(weights[selected]), w.normal, w.view):
            raise ValueError("Reload changed the decision")
        fixtures.append(dict(input=ctx, advice=advice))
    save(out / "fixtures.json", fixtures)
    print(json.dumps(seal, indent=2))


def paired(x, draws):
    low, high = np.quantile(x[draws].mean(axis=1), [.025, .975])
    return [float(x.mean()), float(low), float(high)]


def evaluate_group(worlds, model, hybrid):
    """One independent row per seed. No resampling branches, goals, or weeks."""
    n = len(worlds)
    b = PLAN["bootstrap"]
    draws = np.random.default_rng(b["seed"]).integers(n, size=(b["draws"], n))
    controls = [baselines(w.raw["input"], hybrid) for w in worlds]
    learned = [decisions(w, model) for w in worlds]
    choices = {k: np.stack([row[k] for row in controls]) for k in controls[0]}
    choices["long"] = np.stack([row[0] for row in learned])
    result = {"worlds": n, "branches": sum(len(w.raw["outcomes"]) for w in worlds),
              "declined_invites": int(sum(w.declined.sum() for w in worlds)),
              "invitations": sum(int("invite" in w.raw["outcomes"]) for w in worlds),
              "not_alive_at_end": int(sum((~w.alive[w.view.menu.allowed[0], -1]).sum() for w in worlds))}
    gap = {k: np.stack([w.regret(c) for w, c in zip(worlds, actions, strict=True)])
           for k, actions in choices.items()}
    for g, goal in enumerate(GOALS):
        table = result[goal] = {}
        for name, actions in choices.items():
            chosen = actions[:, g]
            frequencies = Counter(ACTIONS[j] for j in chosen)
            p = np.array(list(frequencies.values())) / n
            paired_rows = list(zip(worlds, chosen, strict=True))
            loss = gap[name][:, :, g]
            change = np.stack([w.net[j] - w.net[w.normal] for w, j in paired_rows])
            worse = (np.delete(change, g, axis=2) < -.1).any(axis=2)
            table[name] = dict(regret=loss.mean(axis=0).tolist(), sd=loss.std(axis=0, ddof=1).tolist(),
                               cross_harm=worse.mean(axis=0).tolist(), actions=dict(frequencies),
                               unique=len(frequencies), top=float(p.max()), hhi=float(p @ p),
                               refused=float(np.mean([w.declined[j] for w, j in paired_rows])),
                               worse_than_ordinary=(change[:, :, g] < 0).mean(axis=0).tolist(),
                               minutes=float(np.mean([w.view.menu.minutes[0, j] for w, j in paired_rows])),
                               uah=float(np.mean([w.view.menu.price[0, j] / 100 for w, j in paired_rows])))
        long = table["long"]
        reasons = Counter(row[1][g] for row in learned)
        long["reasons"] = dict(reasons)
        long["coverage"] = reasons["suggest"] / n
        long["paired_vs"] = {k: [paired(diff, draws) for diff in (gap["long"][:, :, g] - gap[k][:, :, g]).T]
                             for k in controls[0]}
    return result


def checks(test, subgroups, cpu_ms):
    decisions = {}
    for goal in GOALS:
        row = test[goal]["long"]
        ref = test[goal]["hybrid"]
        conditions = dict(
            better=all(v[-1][2] < 0 for v in row["paired_vs"].values()),
            early=all(v[0] <= 0 for v in row["paired_vs"]["hybrid"][:2]),
            sizes_and_transfer=all(s[goal]["long"]["paired_vs"]["hybrid"][-1][0] <= 0
                                   for s in subgroups),
            cross_harm=row["cross_harm"][-1] <= ref["cross_harm"][-1] + .05,
            social=row["refused"] <= ref["refused"] + .05,
            variety=row["unique"] >= 3 and row["top"] <= .8,
            coverage=row["coverage"] >= .3, cpu=cpu_ms < 5)
        decisions[goal] = dict(eligible=all(conditions.values()), gates=conditions)
    return decisions


def benchmark(worlds, model, hybrid, repeats=5):
    # Same menu and one requested goal. Exclude simulation/training/file IO.
    inputs = [w.raw["input"] for w in worlds]

    def run(fn):
        fn(inputs[0])
        timings = []
        for _ in range(repeats):
            start = time.process_time_ns()
            for ctx in inputs:
                fn(ctx)
            timings.append((time.process_time_ns() - start) / len(inputs) / 1e6)
        return dict(median=float(np.median(timings)), runs=timings)

    return dict(rule=run(lambda c: simple_rule([c["offers"]])[0, 0]),
                hybrid=run(lambda c: scores(encode(c)[1], hybrid)[0][0, :, 0].argmax()),
                long=run(lambda c: advise(model, c, GOALS[0])))


def evaluate(directory, out):
    model = load()
    seal = read(HERE / "seal.json")
    seen = set()
    report = {"weights": seal["weights"], "data": {}}
    for name in ("train", "validation"):
        digest = checksum(directory / (name + ".jsonl"))
        if digest != seal["data"][name]:
            raise ValueError("Data do not match training seal")
        dataset(directory, name, seen)
        report["data"][name] = digest
    test, transfer = [dataset(directory, name, seen) for name in ("test", "transfer")]
    hybrid = load_v2(HYBRID)
    for name, rows in (("test", test), ("transfer", transfer)):
        report["data"][name] = checksum(directory / (name + ".jsonl"))
        report[name] = evaluate_group(rows, model, hybrid)
    sizes = {}
    groups = [report["transfer"]]
    for people in sorted({w.raw["people"] for w in test}):
        group = evaluate_group([w for w in test if w.raw["people"] == people], model, hybrid)
        groups.append(group)
        sizes[people] = {g: dict(paired_vs_hybrid=group[g]["long"]["paired_vs"]["hybrid"],
                                 cross_harm=group[g]["long"]["cross_harm"]) for g in GOALS}
    report["test_by_size"] = sizes
    cpu = benchmark(test + transfer, model, hybrid)
    report["decision"] = checks(report["test"], groups, cpu["long"]["median"])
    out.mkdir(parents=True, exist_ok=False)
    save(out / "evaluation.json", report)
    save(out / "cpu_ms.json", cpu)
    print(json.dumps(report["decision"], indent=2))
    print(json.dumps(cpu, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=["train", "evaluate"])
    p.add_argument("directory", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    if args.phase == "train":
        train(args.directory, args.out)
    else:
        evaluate(args.directory, args.out)
