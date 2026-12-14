"""Fit and seal on train + validation; only then read the two held-out cohorts."""
import argparse
import json
from pathlib import Path
import platform
import subprocess

from lab.initiatives import train as v1  # sets BLAS thread counts before numpy
import numpy as np
import scipy
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier

from .generate import HERE, PROTOCOL, SPLITS, check_splits, now, paths, save, seeds, sha
from .infer import FEATURES, ORDERING, SCHEMA, TARGETS, checked, predict

CANDIDATES = PROTOCOL["candidates"]
FROZEN = HERE.parent / "weights.json"
STAMP = {"engine_fnv1a": "b3f1d1f877e4e9c4", "generator_fnv1a": "7563ed852fab9616",
         "pack": PROTOCOL["pack"], "weeks": PROTOCOL["weeks"],
         "horizon_weeks": PROTOCOL["horizon_weeks"]}
FROZEN_SHA = "aa7c4cd07de19e48fa42dc2400800adcdd405aef4cb109d39be10325999847c4"


def load_split(directory, part, hashes, seen):
    files = paths(directory, part)
    if any(sha(p) != hashes[p.name] for p in files):
        raise ValueError("raw checksum mismatch")
    worlds, meta = v1.load(files)  # validates even worlds with zero eligible rows
    spec = SPLITS[part]
    if sorted(worlds) != list(seeds(spec)):
        raise ValueError(f"unexpected world range for {part}")
    if any(meta[k] != v for k, v in dict(STAMP, people=spec["people"]).items()):
        raise ValueError(f"wrong cohort or simulator version in {part}")
    digests = {w["digest"] for w in worlds.values()}
    if not seen.isdisjoint(digests):
        raise ValueError("repeated world across splits")
    seen.update(digests)
    return worlds


def logistic(z, y):
    # If there is no publication, the conditional head has no denominator.
    if len(y) == 0 or np.ptp(y) == 0:
        return {"constant": float(y[0]) if len(y) else 0.}
    fit = LogisticRegression(C=1., max_iter=500, tol=1e-8).fit(z, y)
    return dict(w=v1.pack(fit.coef_[0]), b=v1.pack(fit.intercept_[0]))


def network(z, y, vz, vy):
    if np.ptp(y) == 0:
        return {"constant": float(y[0])}, 0
    net = MLPClassifier(hidden_layer_sizes=(8,), random_state=17, activation="relu",
                        batch_size=min(128, len(y)), learning_rate_init=.005)
    best = float("inf")
    for epoch in range(1, 31):
        net.partial_fit(z, y, classes=[0., 1.])
        score = v1.losses(vy, net.predict_proba(vz)[:, 1]).mean()
        if score < best:
            best = score
            w, out = net.coefs_
            b, bias = net.intercepts_
            head = dict(w=v1.pack(w), b=v1.pack(b), out=v1.pack(out[:, 0]), bias=v1.pack(bias[0]))
            best_epoch = epoch
    return head, best_epoch


def fit(train, validation):
    if not train or not validation:
        raise ValueError("empty training or validation cohort")
    x, vx = v1.features(train), v1.features(validation)
    model = dict(schema=SCHEMA, features=FEATURES, ordering=ORDERING, **v1.normalize(x))
    z, vz = v1.transform(x, model), v1.transform(vx, model)
    track = x[:, :4].argmax(axis=1)
    epochs = {}
    for key in TARGETS:
        y = v1.target(train, key)
        rates = [y[track == i].mean() if (track == i).any() else y.mean() for i in range(4)]
        net, epochs[key] = network(z, y, vz, v1.target(validation, key))
        model[key] = dict(track=v1.pack(rates), logistic=logistic(z, y), network=net)
    published = v1.target(train, "published").astype(bool)
    model["conditional"] = logistic(z[published], v1.target(train, "adopted")[published])
    return model, epochs


def forecasts(rows, model, frozen):
    """Same row order for all methods. Exported weights only, never sklearn objects."""
    fresh = {name: np.array([predict(model, r["x"], name) for r in rows]) for name in CANDIDATES}
    x = v1.features(rows)
    old = [v1.predict(frozen, x, t) for t in TARGETS]
    for name in old[0]:
        pair = np.column_stack([o[name] for o in old])
        for p, a in pair:
            checked(p, a)
        fresh["v1_" + name] = pair
    if list(fresh) != CANDIDATES + PROTOCOL["frozen"]:
        raise ValueError("unexpected forecast methods")
    return fresh


def outcomes(rows):
    return np.column_stack([v1.target(rows, t) for t in TARGETS])


def losses(y, p):
    return {"brier": (p - y) ** 2, "log_loss": v1.losses(y, p)}


def select(y, predictions):
    scores = {m: {k: float(v.mean()) for k, v in losses(y, p).items()}
              for m, p in predictions.items()}
    # min preserves protocol order on exact ties. The frozen comparators cannot win.
    best = min(CANDIDATES, key=lambda m: (scores[m]["brier"], scores[m]["log_loss"]))
    return best, scores


def summary(y, forecasts_by_method, *, bins=False):
    """Marginal scores. No outcome → no rate or error, not zero error."""
    if not len(y):
        return {"n": 0}
    report = {"n": len(y)}
    for i, target in enumerate(TARGETS):
        observed = y[:, i]
        values = report[target] = {"successes": int(observed.sum()), "rate": observed.mean()}
        for method, pair in forecasts_by_method.items():
            p = pair[:, i]
            nb = PROTOCOL["calibration_bins"]
            bucket = np.minimum((nb * p).astype(int), nb - 1)
            signed = np.bincount(bucket, weights=p - observed, minlength=nb)
            result = dict(predicted=p.mean(), gap=(p - observed).mean(),
                          ece=np.abs(signed).sum() / len(y),
                          **{k: v.mean() for k, v in losses(observed, p).items()})
            if bins:
                result["bins"] = []
                for k in np.unique(bucket):
                    inside = bucket == k
                    result["bins"].append(dict(bin=int(k), n=int(inside.sum()),
                                               p=p[inside].mean(), rate=observed[inside].mean()))
            values[method] = result
    return report


def paired(y, predictions, index, draws, selected):
    """One count vector per draw, shared by all methods, rows and targets."""
    n = draws.shape[1]
    sizes = np.bincount(index, minlength=n)
    denom = draws @ sizes
    keep = denom > 0
    if np.count_nonzero(sizes) < 2 or not keep.any():
        return None
    errors = {m: losses(y, p) for m, p in predictions.items()}
    contrasts = [(m, "v1_track") for m in predictions if m != "v1_track"]
    contrasts.extend([(selected, "v1_logistic"), ("network", "logistic"), ("joint", "logistic")])
    result = {}
    for new, old in contrasts:
        metrics = result[f"{new}_minus_{old}"] = {}
        for loss in errors[new]:
            diff = errors[new][loss] - errors[old][loss]
            values = metrics[loss] = {}
            for key, v in zip((*TARGETS, "mean"), (*diff.T, diff.mean(axis=1)), strict=True):
                sums = np.bincount(index, weights=v, minlength=n)
                deltas = (draws @ sums)[keep] / denom[keep]
                values[key] = dict(delta=v.mean(), ci95=v1.ci(deltas))
    return result


def evaluate(train, worlds, model, frozen, rng):
    order = sorted(worlds)
    rows = v1.rows_for(worlds, order)
    if not rows:
        raise ValueError("no complete proposals to score")
    y, pred = outcomes(rows), forecasts(rows, model, frozen)
    index = np.repeat(np.arange(len(order)), [len(worlds[s]["rows"]) for s in order])
    n = len(order)
    draws = rng.multinomial(n, np.full(n, 1/n), PROTOCOL["bootstrap"]["draws"])
    groups = {t: mask == 1 for t, mask in zip(FEATURES[:4], v1.features(rows).T[:4])}
    rare = v1.groups(train, rows)["rare"]
    groups.update(rare=rare, common=~rare)
    sections = {}
    for key, mask in groups.items():
        sub = {m: p[mask] for m, p in pred.items()}
        sections[key] = dict(worlds=len(np.unique(index[mask])), **summary(y[mask], sub))
    return dict(overall=summary(y, pred, bins=True), groups=sections,
                paired=paired(y, pred, index, draws, model["selected"]))


def passes(evaluations, selected, reference):
    """Pre-registered gate; cannot select a different winner on test or transfer."""
    for part in ("test", "transfer"):
        paired_result = evaluations[part]["paired"]
        if paired_result is None:
            return False
        comparison = paired_result[f"{selected}_minus_{reference}"]
        if comparison["brier"]["mean"]["ci95"][1] >= 0 or comparison["log_loss"]["mean"]["delta"] > 0:
            return False
    return True


def fixtures(rows, model):
    x = v1.features(rows)
    chosen = v1.fixtures(x, {t: {} for t in TARGETS})
    return [dict(x=r["x"], pairs={m: predict(model, r["x"], m) for m in CANDIDATES})
            for r in chosen]


def run(directory):
    check_splits(SPLITS)
    if (sha(FROZEN) != FROZEN_SHA or v1.FEATURES != FEATURES or v1.TARGETS != TARGETS
            or v1.ORDERING != ORDERING or PROTOCOL["log_loss_epsilon"] != 1e-12):
        raise ValueError("frozen v1 contract changed")
    frozen = json.loads(FROZEN.read_text())
    generation = json.loads((directory / "generation.json").read_text())
    if generation["protocol_sha256"] != sha(HERE / "protocol.json"):
        raise ValueError("protocol changed since generation")
    seen, counts = set(), {}

    def read(part):
        worlds = load_split(directory, part, generation["shards_sha256"], seen)
        counts[part] = v1.counts(worlds, sorted(worlds))
        return worlds

    tr, va = read("train"), read("validation")
    train, validation = [v1.rows_for(w, sorted(w)) for w in (tr, va)]
    model, epochs = fit(train, validation)
    forecasts(train, model, frozen)  # audit bounds on training rows too, not used for scoring
    vp = forecasts(validation, model, frozen)
    vy = outcomes(validation)
    best, scores = select(vy, vp)
    model["selected"] = best
    weights = directory / "weights.json"
    save(weights, model)
    save(directory / "validation.json", dict(selected=best, epochs=epochs, scores=scores,
                                             details=summary(vy, vp), weights_sha256=sha(weights)))
    save(directory / "fixtures.json", fixtures(validation, model))
    print(f"Frozen on validation: {best}, SHA-256 {sha(weights)}", flush=True)

    # No access to either evaluation cohort until selection and export are complete.
    model = json.loads(weights.read_text())
    rng = np.random.default_rng(PROTOCOL["bootstrap"]["seed"])
    evaluations = {part: evaluate(train, read(part), model, frozen, rng)
                   for part in ("test", "transfer")}
    # Record both decisions, including a failed transfer, without changing weights.
    evaluations["passes_vs"] = {m: passes(evaluations, best, m) for m in ("v1_track", "v1_logistic")}
    with (directory / "evaluation.json").open("x", encoding="utf8") as out:
        json.dump(evaluations, out, indent=1, allow_nan=False)
        out.write("\n")
    source = [HERE.parent / "train.py", FROZEN, Path(PROTOCOL["generator"]),
              Path("Cargo.lock"), Path("Cargo.toml"), Path("core/Cargo.toml"),
              Path("data/initiative-needs/needs.jsonl"), Path("lab/study-v1.json"),
              Path("data/world/migration.toml"), Path("data/world/start_cities.toml"),
              *sorted(Path("data/world/kyiv-2019").glob("*.*")),
              *[HERE / n for n in ("protocol.md", "generate.py", "experiment.py", "infer.py")]]
    manifest = dict(protocol=PROTOCOL, **generation, **STAMP, counts=counts,
                    rules={"cohort": "accepted Propose with full 26-week follow-up; both unconditional",
                           "unit": "one row per proposal; split and bootstrap whole worlds",
                           "selection": "min validation mean Brier, mean log loss, then candidate order",
                           "details": "lab/initiatives/v2/protocol.md"},
                    evaluated_utc=now(), python=platform.python_version(), platform=platform.platform(),
                    numpy=np.__version__, scipy=scipy.__version__, sklearn=sklearn.__version__,
                    checkout=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                    source_sha256={str(p.resolve().relative_to(Path.cwd())): sha(p) for p in source},
                    result_sha256={n: sha(directory / n) for n in
                                   ("weights.json", "validation.json", "evaluation.json", "fixtures.json")})
    save(directory / "manifest.json", manifest)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    run(cli.parse_args().directory)
