"""Local observer. The model can inspect a priced menu, never a World or an outcome."""
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

from sample import HERE, PLAN, checksum

sys.path.insert(0, str(HERE.parent / "choice"))
from model import ACTIONS, GOALS, simple_rule
from model_v2 import SCHEMA, load_v2, scores, visible

HYBRID = HERE.parent / "choice/weights_v2.json"
FEATURES = ["energy", "mood", "fatigue", "company", "theory", "practice", "error",
            "gap", "studied", "part", "recent_sessions", "own_relation", "own_trust",
            "own_hurt", "own_meetings", "relevant_to_skill"]
COLUMNS = [SCHEMA.index(k) for k in FEATURES]
CANDIDATES = ["mean", *(f"ridge-{p}" for p in PLAN["ridge"])]


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def unpack(data):
    if (set(data) != {"version", "actions", "goals", "features", "name", "n", "mu",
                      "scale", "bias", "coef", "se"}
            or data["version"] != PLAN["version"] or data["features"] != FEATURES
            or data["actions"] != ACTIONS or data["goals"] != GOALS
            or data["name"] not in CANDIDATES):
        raise ValueError("Unknown weights schema")
    a, d, g = len(ACTIONS), len(FEATURES), len(GOALS)
    model = {}
    for key, shape in dict(n=(a,), mu=(a, d), scale=(a, d), bias=(a, g),
                           coef=(a, d, g), se=(a, g)).items():
        x = np.asarray(data[key])
        if (x.shape != shape or x.dtype.kind not in "iuf" or not np.isfinite(x).all()
                or (np.abs(x) > 1e6).any()):
            raise ValueError("Bad weights: " + key)
        model[key] = x
    if (model["n"].dtype.kind not in "iu" or (model["n"] < 0).any()
            or (model["n"] > model["n"][0]).any() or (model["scale"] < 0.1).any()
            or (model["se"] < 0).any() or (model["mu"] < 0).any() or (model["mu"] > 1).any()
            or any(model[k][0].any() for k in ("coef", "bias", "se"))):
        raise ValueError("Invalid normalization, support, uncertainty or nonzero pause")
    return model


def load(directory=HERE):
    directory = Path(directory)
    seal = read(directory / "seal.json")
    path = directory / "weights.json"
    if (seal["weights"] != checksum(path) or seal["hybrid"] != checksum(HYBRID)
            or seal["protocol"] != checksum(HERE / "protocol.json")):
        raise ValueError("Training seal mismatch")
    return unpack(read(path))


def encode(context):
    if not isinstance(context, dict) or set(context) != {"ordinary", "offers"}:
        raise ValueError("Only the pre-decision menu is allowed")
    offers = context["offers"]
    if (not isinstance(offers, list) or not 2 <= len(offers) < len(ACTIONS)
            or not all(isinstance(o, dict) and isinstance(o.get("context"), dict) for o in offers)):
        raise ValueError("Invalid menu")
    v = visible([offers])
    normal = ACTIONS.index(context["ordinary"])
    if not v.menu.allowed[0, normal] or len(offers) - int(normal != 0) < 2:
        raise ValueError("Incomplete menu")
    # First 13 #9 features describe the same actor and topic for all actions.
    if any(o["x"][:13] != offers[0]["x"][:13] for o in offers):
        raise ValueError("Mixed contexts")
    return normal, v


def choose(model, normal, v):
    """Return one proposal or abstention per goal; wait is an actual recommendation."""
    z = (v.x[0][:, COLUMNS] - model["mu"]) / model["scale"]
    # Out-of-support in the shared energy, mood, fatigue or company context.
    allowed = v.menu.allowed[0] & (model["n"] >= PLAN["minimum_support"])
    known = (np.abs(z[:, :4]) <= 4).all(axis=1)
    allowed &= known
    if not allowed[normal] or allowed.sum() < 3:
        return [(None, "unfamiliar")] * len(GOALS)
    gross = model["bias"] + np.einsum("ij,ijk->ik", z, model["coef"])
    net = v.menu.net(gross[None, :, :])[0]
    net[~allowed] = -np.inf
    result = []
    for g in range(len(GOALS)):
        best = int(net[:, g].argmax())
        diff = net[best] - net[normal]
        # Conservative heuristic, not an individual prediction interval.
        threshold = max(PLAN["minimum_edge"], model["se"][best, g] + model["se"][normal, g])
        if diff[g] < threshold:
            result.append((None, "weak_edge"))
        elif min(diff) < -PLAN["max_predicted_cross_loss"]:
            result.append((None, "conflict"))
        else:
            result.append((ACTIONS[best], "suggest"))
    return result


def advise(model, context, goal, *, player_turn=False, other_goal=None):
    if player_turn:
        return None, "player"
    if other_goal is not None and other_goal != goal:
        return None, "conflict"
    if not isinstance(goal, str) or goal not in GOALS:
        return None, "unknown_goal"
    try:
        normal, v = encode(context)
    except (ValueError, KeyError, TypeError, OverflowError):
        return None, "unfamiliar"
    return choose(model, normal, v)[GOALS.index(goal)]


def baselines(context, hybrid):
    normal, v = encode(context)
    current = scores(v, hybrid)[0][0].argmax(axis=0)
    return dict(ordinary=np.full(len(GOALS), normal), wait=np.zeros(len(GOALS), dtype=int),
                rule=simple_rule(v.groups)[0], hybrid=current)


def observe(model, exe, seed, people):
    raw = subprocess.check_output([exe, "--seed", str(seed), "--people", str(people), "--observe"])
    row = json.loads(raw)
    if "outcomes" in row or row["seed"] != seed or row["people"] != people:
        raise ValueError("Wrong observer response")
    advice = {g: advise(model, row["input"], g) for g in GOALS}
    return {k: row[k] for k in ("seed", "people", "resident", "subject", "at", "journal")} | {
        "ordinary": row["input"]["ordinary"], "advice": advice}


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe", type=Path)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--people", type=int, default=12)
    args = p.parse_args()
    print(json.dumps(observe(load(), args.exe.resolve(strict=True), args.seed, args.people),
                     ensure_ascii=False, indent=2))
