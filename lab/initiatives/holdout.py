"""Score the frozen paired heads on worlds outside the original 9101..9300 run."""
import argparse
import json
from pathlib import Path

import train


def score(files):
    worlds, metadata = train.load(files)
    if min(worlds) <= 9300:
        raise ValueError("holdout overlaps the original forecast experiment")
    rows = train.rows_for(worlds, sorted(worlds))
    if not rows:
        raise ValueError("no proposals with a full 26-week outcome")
    x = train.features(rows)
    model = json.loads(Path(__file__).with_name("weights.json").read_text())
    predictions = {key: train.predict(model, x, key) for key in ("published", "adopted")}
    results = dict(metadata=metadata, worlds=len(worlds), proposals=len(rows),
                   first=min(worlds), last=max(worlds), scores={})
    for method, published in predictions["published"].items():
        adopted = predictions["adopted"][method]
        if not ((adopted >= 0) & (adopted <= published) & (published <= 1)).all():
            raise ValueError(f"{method} violates the probability constraint")
        scores = {}
        for key, output in predictions.items():
            observed = train.target(rows, key)
            scores[key] = dict(count=int(observed.sum()), observed=float(observed.mean()),
                               expected=float(output[method].mean()),
                               brier=float(((observed - output[method]) ** 2).mean()))
        results["scores"][method] = scores
    return results


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("files", type=Path, nargs="+")
    print(json.dumps(score(cli.parse_args().files), indent=2, ensure_ascii=False, allow_nan=False))
