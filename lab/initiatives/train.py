"""Offline experiment. Only the named, ordered x vector ever reaches a predictor."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path

for var in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ[var] = "1"

import numpy as np
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier


VERSION = "initiatives-v1"
FEATURES = [
    "venture", "research", "civic", "art", "has_parent", "invited",
    "energy", "health", "mood", "fatigue", "conscientiousness", "openness",
    "field_skill", "log1p_cash_uah", "other_adults", "other_matching_jobs",
]
TARGETS = ("published", "adopted")
WEEK = 7 * 24 * 60
DRAWS = 5000
RARE_BELOW = 10


def validate(world):
    if world["accepted"] < len(world["rows"]):
        raise ValueError("more examples than accepted proposals")
    for row in world["rows"]:
        if row["created"] + 26 * WEEK > world["until"]:
            raise ValueError("incomplete horizon")
        x, y = row["x"], row["y"]
        if (len(x) != len(FEATURES) or not np.isfinite(x).all()
                or any(v not in (0, 1) for v in x[:6]) or sum(x[:4]) != 1):
            raise ValueError("invalid proposal features")
        if (set(y) != {*TARGETS, "stopped", "positive_net"}
                or not all(isinstance(v, bool) for v in y.values())
                or (y["stopped"] and y["published"])
                or (y["adopted"] and not y["published"])
                or (y["positive_net"] and not (y["adopted"] and x[0]))):
            raise ValueError("inconsistent targets")


def load(paths):
    """Validate every shard, including seeds of worlds with no eligible rows."""
    digest = hashlib.sha256()
    worlds = {}
    protocol = None
    for path in paths:
        with path.open("rb") as stream:
            line = stream.readline()
            digest.update(line)
            header = json.loads(line)
            seed, count = header.pop("seed"), header.pop("worlds")
            if (header["schema"] != VERSION or header["features"] != FEATURES
                    or header["horizon_weeks"] != 26 or seed < 9101 or count < 1):
                raise ValueError("wrong feature order, version, horizon or seed")
            for expected in range(seed, seed + count):
                line = stream.readline()
                if not line:
                    raise ValueError("truncated world range")
                digest.update(line)
                w = json.loads(line)
                meta = dict(header, pack=w["pack"])
                if protocol is not None and protocol != meta:
                    raise ValueError("mixed protocols")
                protocol = meta
                if expected in worlds or w["seed"] != expected:
                    raise ValueError("duplicate or unexpected world")
                if not 12 <= header["people"] <= 20 or w["until"] != header["weeks"] * WEEK:
                    raise ValueError("unexpected population or simulation length")
                validate(w)
                worlds[expected] = w
            if stream.read().strip():
                raise ValueError("extra worlds in shard")
    if not worlds or len(worlds) != max(worlds) - min(worlds) + 1:
        raise ValueError("expected a contiguous range of seeds")
    return worlds, dict(protocol, sha256=digest.hexdigest())


def split(worlds):
    seeds = sorted(worlds)
    n = len(seeds)
    if n < 10:
        raise ValueError("pilot only: use at least ten worlds for fitting")
    a, b = n * 70 // 100, n * 85 // 100
    return seeds[:a], seeds[a:b], seeds[b:]


def rows_for(worlds, seeds):
    return [r for s in seeds for r in worlds[s]["rows"]]


def counts(worlds, seeds):
    rows = rows_for(worlds, seeds)
    accepted = sum(worlds[s]["accepted"] for s in seeds)
    return dict(first=seeds[0], last=seeds[-1], worlds=len(seeds), accepted=accepted,
                complete=len(rows), censored=accepted-len(rows),
                **{k: sum(r["y"][k] for r in rows) for k in (*TARGETS, "stopped", "positive_net")})


def features(rows):
    return np.asarray([r["x"] for r in rows], dtype=float)


def target(rows, key):
    return np.array([r["y"][key] for r in rows], dtype=float)


def normalize(x):
    scale = x.std(axis=0)
    return {"mean": x.mean(axis=0).tolist(), "scale": np.where(scale > 0, scale, 1).tolist()}


def transform(x, model):
    return (x - model["mean"]) / model["scale"]


def losses(y, p):
    p = np.clip(p, 1e-12, 1 - 1e-12)
    return -y * np.log(p) - (1-y) * np.log1p(-p)


def pack(a):
    return np.round(a, 8).tolist()


def predict(model, x, key):
    """Run the actual exported weights; no fitted sklearn objects are required."""
    z = transform(x, model)
    head = model[key]
    linear = head["logistic"]
    net = head["network"]
    hidden = np.maximum(0, z @ net["w"] + net["b"])
    return {
        "track": np.asarray(head["track"])[x[:, :4].argmax(1)],
        "logistic": 1 / (1 + np.exp(-(z @ linear["w"] + linear["b"]))),
        "network": 1 / (1 + np.exp(-(hidden @ net["out"] + net["bias"]))),
    }


def fit(train, valid):
    # There is deliberately no test argument. Even track fallback and scaling are train-only.
    x, vx = features(train), features(valid)
    model = dict(schema=VERSION, features=FEATURES, **normalize(x))
    z, vz = transform(x, model), transform(vx, model)
    selection = {}
    for key in TARGETS:
        y, vy = target(train, key), target(valid, key)
        if len(np.unique(y)) != 2:
            raise ValueError(f"not enough training outcomes for {key}")
        track = x[:, :4].argmax(1)
        rates = [y[track == i].mean() if (track == i).any() else y.mean() for i in range(4)]
        logistic = LogisticRegression(max_iter=500, tol=1e-8).fit(z, y)
        head = model[key] = dict(track=pack(rates),
                                 logistic=dict(w=pack(logistic.coef_[0]), b=pack(logistic.intercept_[0])))
        net = MLPClassifier(hidden_layer_sizes=(8,), random_state=17, activation="relu",
                            batch_size=min(128, len(y)), learning_rate_init=0.005)
        history = []
        for _ in range(30):
            net.partial_fit(z, y, classes=[0., 1.])
            loss = float(losses(vy, net.predict_proba(vz)[:, 1]).mean())
            if not history or loss < min(history):
                w, out = net.coefs_
                b, bias = net.intercepts_
                head["network"] = dict(w=pack(w), out=pack(out[:, 0]), b=pack(b), bias=pack(bias[0]))
            history.append(loss)
        scores = {name: float(losses(vy, p).mean()) for name, p in predict(model, vx, key).items()}
        selection[key] = dict(epoch=history.index(min(history))+1, log_loss=scores,
                              selected=min(scores, key=scores.get))
    return model, selection


def ci(values):
    return np.quantile(values, [.025, .975]).tolist()


def evaluate(y, scores, index, draws):
    """Pool rows, but resample whole test worlds with the same draws for every model."""
    n_worlds = draws.shape[1]
    size = np.bincount(index, minlength=n_worlds)
    den = draws @ size
    valid = den > 0

    def resample(v):
        sums = np.bincount(index, weights=v, minlength=n_worlds)
        return (draws @ sums)[valid] / den[valid]

    result = dict(n=len(y), positives=int(y.sum()), rate=y.mean(), rate_ci95=ci(resample(y)))
    bootstrap = {}
    for name, p in scores.items():
        bucket = np.minimum((10 * p).astype(int), 9)
        bins = []
        for k in np.unique(bucket):
            mask = bucket == k
            bins.append(dict(bin=int(k), n=int(mask.sum()), observed=y[mask].mean(),
                             predicted=p[mask].mean()))
        ece = sum(b["n"] * abs(b["predicted"] - b["observed"]) for b in bins) / len(y)
        err = dict(brier=(p-y)**2, log_loss=losses(y, p), gap=p-y)
        bootstrap[name] = {k: resample(v) for k, v in err.items()}
        result[name] = dict(predicted=p.mean(), ece10=ece, bins=bins,
                            ci95={k: ci(v) for k, v in bootstrap[name].items()},
                            **{k: v.mean() for k, v in err.items()})
    for a, b in (("logistic", "track"), ("network", "track"), ("network", "logistic")):
        result[f"{a}_minus_{b}_ci95"] = {k: ci(bootstrap[a][k] - bootstrap[b][k])
                                         for k in ("brier", "log_loss")}
    return result


def groups(train, test):
    def pair(r):
        return r["x"][:4].index(1), r["field"]
    freq = Counter(map(pair, train))
    rare = np.array([freq[pair(r)] < RARE_BELOW for r in test])
    venture = features(test)[:, 0] == 1
    positive = target(test, "positive_net").astype(bool)
    used = target(test, "adopted").astype(bool)
    return dict(rare=rare, common=~rare, venture=venture, other=~venture,
                positive_net=positive, used_venture_nonpositive=used & venture & ~positive)


def audit(y, forecasts, mask, index):
    if not mask.any():
        return None
    return dict(n=int(mask.sum()), worlds=len(np.unique(index[mask])), rate=y[mask].mean(),
                **{k: dict(predicted=p[mask].mean(), brier=((p[mask]-y[mask])**2).mean(),
                           gap=(p[mask]-y[mask]).mean()) for k, p in forecasts.items()})


def gap_contrast(y, forecasts, a, b, index, draws):
    """Paired difference in mean overprediction, omitting draws missing a group."""
    def sums(mask, v):
        return np.bincount(index[mask], weights=v[mask], minlength=draws.shape[1])

    na, nb = (draws @ sums(mask, np.ones(len(y))) for mask in (a, b))
    keep = (na > 0) & (nb > 0)
    if not keep.any():
        return None
    result = {}
    for name, p in forecasts.items():
        error = p-y
        left = (draws @ sums(a, error))[keep] / na[keep]
        right = (draws @ sums(b, error))[keep] / nb[keep]
        result[name] = dict(gap_difference=error[a].mean()-error[b].mean(),
                            ci95=ci(left-right))
    return result


def fixtures(x, predictions):
    # Prefer one per track, then invited/derived. Fall back to other distinct rows.
    chosen = []
    for col in range(6):
        for i in np.flatnonzero(x[:, col]):
            if i not in chosen:
                chosen.append(i)
                break
    extra = [i for i in range(len(x)) if i not in chosen]
    chosen.extend(extra[:6-len(chosen)])
    return [dict(x=x[i].tolist(), **{
        k: {name: p[i] for name, p in head.items()} for k, head in predictions.items()
    }) for i in chosen]


def train(worlds, meta, dest):
    parts = split(worlds)
    tr, va, te = [rows_for(worlds, seeds) for seeds in parts]
    if not tr or not va or len(te) < 6:
        raise ValueError("insufficient complete proposals; increase the number of worlds")
    model, selection = fit(tr, va)
    report = dict(protocol=meta, numpy=np.__version__, sklearn=sklearn.__version__,
                  splits={name: counts(worlds, seeds)
                          for name, seeds in zip(("train", "validation", "test"), parts)},
                  validation=selection, rare_below=RARE_BELOW, bootstrap_draws=DRAWS)
    seeds = parts[2]
    index = np.repeat(np.arange(len(seeds)), [len(worlds[s]["rows"]) for s in seeds])
    draws = np.random.default_rng(2026).multinomial(len(seeds), np.full(len(seeds), 1/len(seeds)), DRAWS)
    x = features(te)
    predictions = {k: predict(model, x, k) for k in TARGETS}
    masks = groups(tr, te)
    for key, forecasts in predictions.items():
        y = target(te, key)
        report[key] = evaluate(y, forecasts, index, draws)
        report[key]["audit"] = {name: audit(y, forecasts, mask, index) for name, mask in masks.items()}
        report[key]["contrasts"] = {
            f"{a}_minus_{b}": gap_contrast(y, forecasts, masks[a], masks[b], index, draws)
            for a, b in (("rare", "common"), ("venture", "other"),
                         ("positive_net", "used_venture_nonpositive"))
        }
    report["adoption_above_publication"] = {
        k: int((predictions["adopted"][k] > p).sum()) for k, p in predictions["published"].items()
    }
    dest.mkdir(parents=True, exist_ok=True)
    for name, data in [("weights", model), ("fixtures", fixtures(x, predictions)), ("evaluation", report)]:
        (dest / f"{name}.json").write_text(json.dumps(data, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(json.dumps(dict(splits=report["splits"], validation=selection), indent=2))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("shards", type=Path, nargs="+")
    cli.add_argument("--check-only", action="store_true", help="validate the pilot without fitting")
    cli.add_argument("--out", type=Path, default=Path("lab/run/initiatives"))
    args = cli.parse_args()
    worlds, meta = load(args.shards)
    if args.check_only:
        print(json.dumps(counts(worlds, sorted(worlds))))
    else:
        train(worlds, meta, args.out)
