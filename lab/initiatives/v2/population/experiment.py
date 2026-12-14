"""Fit with train only, select with validation only, then read four sealed holdouts."""
import argparse
import json
from pathlib import Path
import platform
import subprocess

from .. import experiment as original  # sets v1 BLAS limits before NumPy import
from ..infer import predict as initial_predict
from .data import (
    BASE_MANIFEST, BASE_MANIFEST_PATH, COHORTS, HERE, HOLDOUT, PROTOCOL, PROTOCOL_PATH,
    TRAIN, VALIDATE, now, save, sha, shards, validate_cohorts, verify_hashes,
)
from .infer import CANDIDATES, FEATURES, REPRESENTATION, SCHEMA, TARGETS, checked, predict, project
from lab.initiatives import train as v1
import numpy as np
import scipy
import sklearn

REFERENCE = ("v1_track", "v1_logistic", "v2_logistic")
FILES = ("weights.json", "validation.json", "evaluation.json", "fixtures.json")


def environment():
    versions = dict(python=platform.python_version(), numpy=np.__version__,
                    scipy=scipy.__version__, sklearn=sklearn.__version__)
    for k, actual in versions.items():
        if actual != BASE_MANIFEST[k]:
            raise ValueError(f"wrong {k}: expected {BASE_MANIFEST[k]}, got {actual}")
    verify_hashes(HERE.parent, BASE_MANIFEST["result_sha256"])
    if list(CANDIDATES) != PROTOCOL["candidates"] or ["anchor_share", *REFERENCE] != PROTOCOL["comparators"]:
        raise ValueError("unexpected candidate or comparator list")
    return versions


def read_cohort(directory, cohort, hashes, seen):
    paths = [p for _, p in shards(directory, cohort)]
    if any(sha(p) != hashes[p.name] for p in paths):
        raise ValueError(f"raw checksum mismatch in {cohort}")
    worlds, meta = v1.load(paths)
    spec = COHORTS[cohort]
    if sorted(worlds) != list(range(spec["seed"], spec["seed"] + spec["worlds"])):
        raise ValueError(f"unexpected seed range in {cohort}")
    if any(meta[k] != v for k, v in dict(original.STAMP, people=spec["people"]).items()):
        raise ValueError(f"unexpected simulator or population in {cohort}")
    fingerprints = {w["digest"] for w in worlds.values()}
    if not seen.isdisjoint(fingerprints):
        raise ValueError(f"repeated world state in {cohort}")
    seen.update(fingerprints)
    return worlds


def fit(world16, world20):
    if not world16 or not world20:
        raise ValueError("each training cohort needs complete proposals")
    model = {}
    combined = [*world16, *world20]
    for name, representation in REPRESENTATION.items():
        rows = world16 if name == "anchor_share" else combined
        x = np.array([project(r["x"], representation) for r in rows])
        scaling = v1.normalize(x)
        z = v1.transform(x, scaling)
        published = v1.target(rows, "published").astype(bool)
        model[name] = dict(representation=representation, **scaling,
                           published=original.logistic(z, published.astype(float)),
                           adopted_if_published=original.logistic(z[published], v1.target(rows, "adopted")[published]))
    # Temporary valid default for the validation scoring path; never a holdout choice.
    return dict(schema=SCHEMA, features=FEATURES, selected=CANDIDATES[0], models=model)


def forecasts(rows, model, v1_frozen, v2_frozen):
    if not rows:
        raise ValueError("cohort has no complete proposals")
    x = v1.features(rows)
    old = [v1.predict(v1_frozen, x, k) for k in TARGETS]
    result = {f"v1_{k}": np.column_stack([s[k] for s in old]) for k in ("track", "logistic")}
    result["v2_logistic"] = np.array([initial_predict(v2_frozen, r["x"], "logistic") for r in rows])
    result.update({m: np.array([predict(model, r["x"], m) for r in rows]) for m in REPRESENTATION})
    for p in result.values():
        for pub, use in p:
            checked(pub, use)
    return result


def mean_losses(y, pairs):
    return {k: {loss: float(v.mean()) for loss, v in original.losses(y, p).items()}
            for k, p in pairs.items()}


def select(scores):
    def criterion(m):
        by_cohort = [scores[c][m] for c in VALIDATE]
        return max(r["brier"] for r in by_cohort), sum(r["log_loss"] for r in by_cohort) / len(by_cohort)
    return min(CANDIDATES, key=criterion)


def contrasts(y, pairs, index, draws, selected):
    """Paired row-weighted loss differences, resampling whole worlds, including those without eligible rows."""
    worlds = draws.shape[1]
    sizes = np.bincount(index, minlength=worlds)
    denom = draws @ sizes
    nonempty = denom > 0
    if np.count_nonzero(sizes) < 2 or not nonempty.any():
        return None
    losses = {name: original.losses(y, pairs[name]) for name in (*REFERENCE, selected)}
    q = 1 - PROTOCOL["bootstrap"]["alpha"] / len(HOLDOUT)
    result = {}
    for baseline in REFERENCE:
        by_target = result[baseline] = {}
        for metric in ("brier", "log_loss"):
            diffs = losses[selected][metric] - losses[baseline][metric]
            report = by_target[metric] = {}
            for label, col in zip((*TARGETS, "mean"), (*diffs.T, diffs.mean(axis=1)), strict=True):
                totals = draws @ np.bincount(index, weights=col, minlength=worlds)
                estimates = totals[nonempty] / denom[nonempty]
                report[label] = dict(delta=float(col.mean()), ci95=v1.ci(estimates))
                if baseline == "v1_track" and metric == "brier" and label == "mean":
                    report[label]["upper_family95"] = float(np.quantile(estimates, q))
    return {"draws_nonempty": int(nonempty.sum()), "vs": result}


def gate(report, selected):
    result = {}
    for c in HOLDOUT:
        part = report[c]
        s = part["overall"]
        diff = part["paired"]["vs"]["v1_track"] if part["paired"] else None
        result[c] = dict(brier=bool(diff and diff["brier"]["mean"]["upper_family95"] < 0),
                         log_loss=bool(diff and diff["log_loss"]["mean"]["delta"] <= 0),
                         calibration=all(abs(s[t][selected]["gap"]) <= PROTOCOL["max_abs_gap"]
                                         for t in TARGETS))
    return dict(recommend=all(all(g.values()) for g in result.values()), by_cohort=result)


def evaluate(train, worlds, model, v1_frozen, v2_frozen, rng):
    order = sorted(worlds)
    rows = v1.rows_for(worlds, order)
    y, p = original.outcomes(rows), forecasts(rows, model, v1_frozen, v2_frozen)
    selected = model["selected"]
    n = len(order)
    index = np.repeat(np.arange(n), [len(worlds[s]["rows"]) for s in order])
    draws = rng.multinomial(n, np.full(n, 1/n), PROTOCOL["bootstrap"]["draws"])
    rare = v1.groups(train, rows)["rare"]
    masks = {k: col == 1 for k, col in zip(FEATURES[:4], v1.features(rows).T[:4], strict=True)}
    masks.update(rare=rare, common=~rare)
    return dict(overall=original.summary(y, p),
                paired=contrasts(y, p, index, draws, selected),
                groups={k: dict(worlds=int(np.unique(index[mask]).size),
                                **original.summary(y[mask], {selected: p[selected][mask]}))
                        for k, mask in masks.items()})


def run(directory):
    versions = environment()
    validate_cohorts(COHORTS)
    generation = json.loads((directory / "generation.json").read_text())
    hashes = generation["shards_sha256"]
    expected = {p.name for c in COHORTS for _, p in shards(directory, c)}
    if (generation["protocol_sha256"] != sha(PROTOCOL_PATH) or generation["repeated"] != 2
            or set(hashes) != expected):
        raise ValueError("generation audit does not match protocol")
    counts, seen = {}, set()
    original_path = HERE.parent / "weights.json"
    v2_frozen = json.loads(original_path.read_text())
    v1_frozen = json.loads(original.FROZEN.read_text())
    if sha(original.FROZEN) != original.FROZEN_SHA:
        raise ValueError("frozen v1 weights changed")

    def read(c):
        worlds = read_cohort(directory, c, hashes, seen)
        counts[c] = v1.counts(worlds, sorted(worlds))
        return worlds

    def rows(c):
        w = read(c)
        return v1.rows_for(w, sorted(w))

    training = [rows(c) for c in TRAIN]
    validation = {c: rows(c) for c in VALIDATE}
    model = fit(*training)
    scores = {c: mean_losses(original.outcomes(r), forecasts(r, model, v1_frozen, v2_frozen))
              for c, r in validation.items()}
    model["selected"] = select(scores)
    weights = directory / "weights.json"
    save(weights, model)
    save(directory / "validation.json", dict(selected=model["selected"], scores=scores, weights_sha256=sha(weights)))
    xs = v1.features(validation["validate16"] + validation["validate20"])
    examples = [r["x"] for r in v1.fixtures(xs, {t: {} for t in TARGETS})]
    save(directory / "fixtures.json",
         [dict(x=x, predictions={m: predict(model, x, m) for m in REPRESENTATION}) for x in examples])
    print(f"Frozen on validation: {model['selected']}, SHA-256 {sha(weights)}", flush=True)

    # No holdout shard is read before the exclusive write of all three lock files.
    model = json.loads(weights.read_text())
    rng = np.random.default_rng(PROTOCOL["bootstrap"]["seed"])
    combined_train = training[0] + training[1]
    results = {c: evaluate(combined_train, read(c), model, v1_frozen, v2_frozen, rng) for c in HOLDOUT}
    save(directory / "evaluation.json", dict(selected=model["selected"], cohorts=results,
                                              gate=gate(results, model["selected"])))

    paths = [HERE / n for n in ("protocol.md", "protocol.json", "data.py", "experiment.py", "infer.py")]
    sources = {str(p.resolve().relative_to(Path.cwd())): sha(p) for p in paths}
    save(directory / "manifest.json",
         dict(generation, **{k: v for k, v in versions.items() if k != "python"},
              platform=platform.platform(), evaluated_utc=now(), counts=counts,
              protocol=PROTOCOL, checkout=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
              baseline_manifest_sha256=sha(BASE_MANIFEST_PATH),
              source_sha256=sources,
              result_sha256={name: sha(directory / name) for name in FILES}))


def verify_reproduction(directory):
    published, reproduced = [json.loads((p / "manifest.json").read_text()) for p in (HERE, directory)]
    for key in ("protocol_sha256", "shards_sha256", "counts", "source_sha256",
                "baseline_manifest_sha256", "result_sha256"):
        if published[key] != reproduced[key]:
            raise ValueError(f"reproduction mismatch: {key}")
    verify_hashes(directory, published["shards_sha256"])
    verify_hashes(directory, published["result_sha256"])
    print("Population replication: raw, source and result SHA-256 values match.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("--verify", action="store_true", help="compare a completed run to committed artifacts")
    a = p.parse_args()
    (verify_reproduction if a.verify else run)(a.directory)
