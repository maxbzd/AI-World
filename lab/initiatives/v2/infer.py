"""Deterministic CPU forecast from the 16 proposal-time values; Python stdlib only."""
import argparse
import json
import math
from pathlib import Path

FEATURES = [
    "venture", "research", "civic", "art", "has_parent", "invited",
    "energy", "health", "mood", "fatigue", "conscientiousness", "openness",
    "field_skill", "log1p_cash_uah", "other_adults", "other_matching_jobs",
]
TARGETS = ("published", "adopted")
SCHEMA = "initiatives-v2"
ORDERING = "pool_if_adoption_exceeds_publication"


def _linear(z, head):
    return math.fsum(a * b for a, b in zip(z, head["w"], strict=True)) + head["b"]


def _sigmoid(t):
    e = math.exp(-abs(t))
    return 1 / (1 + e) if t >= 0 else e / (1 + e)


def _score(z, head):
    if "constant" in head:
        return head["constant"]
    if "out" not in head:
        return _sigmoid(_linear(z, head))
    columns = zip(*head["w"], strict=True)
    out = math.fsum(
        max(0., _linear(z, {"w": w, "b": b})) * coeff
        for w, b, coeff in zip(columns, head["b"], head["out"], strict=True)
    )
    return _sigmoid(out + head["bias"])


def checked(p, a):
    if not 0 <= a <= p <= 1:
        raise ValueError("forecast must satisfy 0 <= adopted <= published <= 1")
    return p, a


def predict(model, x, method=None):
    """Return (publication, first external use), both unconditional."""
    if (model.get("schema") != SCHEMA or model.get("features") != FEATURES
            or model.get("ordering") != ORDERING):
        raise ValueError("wrong model or proposal feature order")
    if (not isinstance(x, (list, tuple)) or len(x) != len(FEATURES)
            or not all(type(v) in (int, float) and 0 <= v <= 100 for v in x)
            or any(v not in (0, 1) for v in x[:6]) or sum(x[:4]) != 1
            or max(x[10:12]) > 1 or x[15] > x[14] or any(int(v) != v for v in x[14:])):
        raise ValueError("invalid proposal vector")
    if not all(math.isfinite(s) and s > 0 for s in model["scale"]):
        raise ValueError("invalid scale")
    if method is None:
        method = model["selected"]
    z = [(v - m) / s for v, m, s in zip(x, model["mean"], model["scale"], strict=True)]
    if method == "joint":
        p = _score(z, model["published"]["logistic"])
        return checked(p, p * _score(z, model["conditional"]))
    if method == "track":
        p, a = (model[t]["track"][x[:4].index(1)] for t in TARGETS)
    elif method in ("logistic", "network"):
        p, a = (_score(z, model[t][method]) for t in TARGETS)
    else:
        raise ValueError(f"unknown method: {method}")
    if not (0 <= a <= 1 and 0 <= p <= 1):
        raise ValueError("invalid marginal probability")
    if a > p:
        a = p = (a + p) / 2
    return checked(p, a)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("x", type=json.loads, help="JSON array in the order of weights.json:features")
    cli.add_argument("--weights", type=Path, default=Path(__file__).with_name("weights.json"))
    args = cli.parse_args()
    pair = predict(json.loads(args.weights.read_text()), args.x)
    print(json.dumps(dict(zip(TARGETS, pair)), allow_nan=False))
