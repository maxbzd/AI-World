"""Post-selection cross-check, never imported by training or the deployment gate."""
import argparse
from pathlib import Path

import numpy as np

from adviser import ACTIONS, GOALS, HERE, HYBRID, advise, load, load_v2, read
from experiment import baselines, dataset, paired, save
from model import choose, load_weights
from model_v2 import V2
from sample import PLAN, checksum


def direct(row, action, goal):
    """Independent absolute levels, without the experiment's tensors or wait subtraction."""
    values = row["outcomes"][action]["levels"]
    cost = 0.
    if action != "wait":
        o = next(item for item in row["input"]["offers"] if item["action"] == action)
        cost = o["minutes"] / 600 + o["price_minor"] / 120000
    return np.array([pt[goal] - cost for pt in values])


def audit(directory, archived, evaluation):
    if checksum(archived) != V2["reference_weights_sha256"]:
        raise ValueError("Expected #9 v1 weights")
    old, hybrid, long = load_weights(archived), load_v2(HYBRID), load()
    report = read(evaluation)
    result = {}
    for split in ("test", "transfer"):
        if report["data"][split] != checksum(directory / (split + ".jsonl")):
            raise ValueError("Different world series")
        rows = [trial.raw for trial in dataset(directory, split, set())]
        n = len(rows)
        b = PLAN["bootstrap"]
        draws = np.random.default_rng(b["seed"]).integers(n, size=(b["draws"], n))
        result[split] = {}
        for g, goal in enumerate(GOALS):
            scores = []
            for row in rows:
                ctx = row["input"]
                chosen = {k: ACTIONS[indices[g]] for k, indices in baselines(ctx, hybrid).items()}
                bare = [{k: v for k, v in o.items() if k != "context"} for o in ctx["offers"]]
                chosen["v1"] = choose(old["mlp"], goal, bare)
                chosen["long"] = advise(long, ctx, goal)[0] or ctx["ordinary"]
                values = {a: direct(row, a, g) for a in row["outcomes"]}
                oracle = np.max(list(values.values()), axis=0)
                scores.append({k: oracle - values[a] for k, a in chosen.items()})
            losses = {k: np.stack([r[k] for r in scores]) for k in scores[0]}
            for name, expected in report[split][goal].items():
                np.testing.assert_allclose(losses[name].mean(axis=0), expected["regret"],
                                           atol=1e-12, rtol=0)
            result[split][goal] = {
                "v1": losses["v1"].mean(axis=0).tolist(),
                "hybrid_minus_v1": [paired(x, draws) for x in (losses["hybrid"]-losses["v1"]).T],
            }
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("v1_weights", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    save(args.out, audit(args.directory, args.v1_weights, HERE / "evaluation.json"))
