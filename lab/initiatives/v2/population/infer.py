"""Dependency-free inference for the second population-transfer experiment."""
import argparse
import json
import math
from pathlib import Path

from ..infer import FEATURES, TARGETS, checked

SCHEMA = "initiatives-v2-population"
REPRESENTATION = {
    "mixed_none": "none",
    "mixed_share": "share",
    "mixed_raw": "raw",
    "anchor_share": "share",
}
CANDIDATES = ("mixed_none", "mixed_share", "mixed_raw")


def project(x, representation):
    if (not isinstance(x, (list, tuple)) or len(x) != len(FEATURES)
            or not all(type(v) in (int, float) and 0 <= v <= 100 for v in x)
            or any(v not in (0, 1) for v in x[:6]) or sum(x[:4]) != 1
            or max(x[10:12]) > 1 or x[15] > x[14] or any(int(v) != v for v in x[14:])):
        raise ValueError("invalid proposal vector")
    if representation == "none":
        return tuple(x[:-2])
    if representation == "share":
        return (*x[:-2], x[15] / max(1, x[14]))
    if representation == "raw":
        return tuple(x)
    raise ValueError("unknown population representation")


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _vector(value, size):
    return isinstance(value, (list, tuple)) and len(value) == size and all(map(_number, value))


def head_probability(z, head):
    if set(head) == {"constant"}:
        p = head["constant"]
        if not _number(p) or not 0 <= p <= 1:
            raise ValueError("invalid constant probability")
        return p
    if set(head) != {"w", "b"} or not _vector(head["w"], len(z)) or not _number(head["b"]):
        raise ValueError("invalid population logits")
    score = head["b"] + math.fsum(value * weight for value, weight in zip(z, head["w"], strict=True))
    if not math.isfinite(score):
        raise ValueError("invalid population logit")
    exp = math.exp(-abs(score))
    return 1 / (1 + exp) if score >= 0 else exp / (1 + exp)


def predict(artifact, x, method=None):
    """Return two unconditional probabilities. No simulator, NumPy or model server."""
    if artifact.get("schema") != SCHEMA or artifact.get("features") != FEATURES:
        raise ValueError("wrong population model or feature order")
    if artifact.get("selected") not in CANDIDATES or set(artifact.get("models", {})) != set(REPRESENTATION):
        raise ValueError("wrong population model roster")
    name = artifact["selected"] if method is None else method
    if name not in REPRESENTATION:
        raise ValueError("unknown population forecast")
    model = artifact["models"][name]
    if model.get("representation") != REPRESENTATION[name]:
        raise ValueError("wrong population representation")
    values = project(x, model["representation"])
    mean, scale = model["mean"], model["scale"]
    if (not _vector(mean, len(values)) or not _vector(scale, len(values))
            or any(s <= 0 for s in scale)):
        raise ValueError("invalid population normalization")
    z = tuple((v - m) / s for v, m, s in zip(values, mean, scale, strict=True))
    publication = head_probability(z, model["published"])
    conditional = head_probability(z, model["adopted_if_published"])
    return checked(publication, publication * conditional)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("x", type=json.loads, help="16 proposal-time numbers in the recorded order")
    parser.add_argument("--weights", type=Path, default=Path(__file__).with_name("weights.json"))
    parser.add_argument("--method", choices=tuple(REPRESENTATION))
    args = parser.parse_args()
    pair = predict(json.loads(args.weights.read_text()), args.x, args.method)
    print(json.dumps(dict(zip(TARGETS, pair)), allow_nan=False))
