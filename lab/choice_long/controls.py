"""Compare held-out outputs of two historical experiments, without retraining on Studio."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile

PLAN = json.loads(Path(__file__).with_name("protocol.json").read_text())


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def choice(source, exe, out):
    # Import the original evaluator and both original frozen policies from #9.
    sys.path.insert(0, str(source / "lab/choice"))
    import experiment_v2 as e
    from model_v2 import load_v2, V2
    reference = read(e.HERE / "evaluation_v2.json")
    hybrid = load_v2(e.HERE / "weights_v2.json")
    result = {}
    for name, cfg, bounds in (
        ("test", V2, V2["worlds_inclusive"]["test"]),
        ("stress", V2["stress"], V2["stress"]["seeds"]),
    ):
        start, last = bounds
        span = range(start, last + 1)
        path = out / (name + ".jsonl")
        generate(path, exe, cfg, start, len(span))
        data = e.ContextDataset(path, span, parameters=cfg)
        ref = reference[name]["policies"]
        transfers = e.compare(data, hybrid, e.reference())["policies"]

        def vector(d):
            return [d["regret"][0], *(d[g]["regret"][0] for g in e.GOALS)]

        err = max(abs(x-y) for method in ("mlp", "hybrid")
                  for x, y in zip(vector(ref[method]), vector(transfers[method]), strict=True))
        result[name] = dict(points=data.summary["points_per_goal"], error=err,
                            same_data=reference["samples"][name] == data.summary,
                            mlp=vector(transfers["mlp"]), hybrid=vector(transfers["hybrid"]))
    return result


def generate(path, exe, cfg, start, n, *, project=False):
    with path.open("xb") as f:
        subprocess.run([exe, *([] if project else ["--context"]), "--seed", str(start),
                        "--worlds", str(n), "--people", str(cfg["people"]),
                        "--weeks", str(cfg["weeks"])], stdout=f, check=True)


def project(source, exe, out):
    # No rewriting of stamps: use #12's own parser, require a different engine
    # fingerprint, and compare counts and forecasts, not raw digests.
    sys.path.insert(0, str(source))
    from lab.initiatives.v2.population import experiment as e
    from lab.initiatives.v2.population.data import SHARD
    manifest = read(e.HERE / "manifest.json")
    reference = read(e.HERE / "evaluation.json")["cohorts"]
    model = read(e.HERE / "weights.json")
    key = model["selected"]
    results = {}
    old = e.original
    engines = set()
    for cohort in e.HOLDOUT:
        spec = e.COHORTS[cohort]
        shards = e.shards(out, cohort)

        def work(pair):
            start, path = pair
            generate(path, exe, dict(spec, weeks=e.PROTOCOL["weeks"]), start, SHARD, project=True)

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(work, shards))
        worlds, meta = e.v1.load([p for _, p in shards])
        engines.add(meta["engine_fnv1a"])
        if (old.STAMP["engine_fnv1a"] in engines or len(engines) != 1
                or any(meta[k] != v for k, v in old.STAMP.items() if k != "engine_fnv1a")
                or sorted(worlds) != list(range(spec["seed"], spec["seed"] + spec["worlds"]))
                or meta["people"] != spec["people"]):
            raise ValueError("Wrong Studio transfer cohort or executable")
        rows = e.v1.rows_for(worlds, sorted(worlds))
        p = e.forecasts(rows, model, read(old.FROZEN), read(e.HERE.parent / "weights.json"))
        got = old.summary(old.outcomes(rows), p)
        ref = reference[cohort]["overall"]
        err = max(abs(got[t][m][k] - ref[t][m][k]) for t in e.TARGETS
                  for k in ("brier", "gap") for m in ("v2_logistic", key))
        results[cohort] = dict(engine=meta["engine_fnv1a"], n=len(rows), error=err,
                               counts_match=e.v1.counts(worlds, sorted(worlds)) == manifest["counts"][cohort],
                               **{t: got[t][key] for t in e.TARGETS})
    return results


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("task", choices=("choice", "forecast"))
    p.add_argument("original", type=Path, help="unmodified worktree of the corresponding PR")
    p.add_argument("studio_executable", type=Path)
    args = p.parse_args()
    root = args.original.resolve()
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    if head != PLAN["controls"][args.task]:
        p.error("Unexpected reference commit")
    with tempfile.TemporaryDirectory() as tmp:
        check = choice if args.task == "choice" else project
        result = check(root, args.studio_executable.resolve(strict=True), Path(tmp))
    print(json.dumps(result, allow_nan=False, indent=2))
    if not all(r["error"] <= 0.001 for r in result.values()):
        raise SystemExit("Outside preregistered transfer tolerance")


if __name__ == "__main__":
    main()
