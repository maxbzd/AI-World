"""CPU-only training. Run on the anonymous output of the Rust lab example."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path

for var in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ[var] = "1"
import numpy as np
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.neural_network import MLPClassifier, MLPRegressor

FORMATS = ["book", "course", "video", "practice", "mentor", "conference"]
VERSION = "study-v1"


def load(path):
    seeds, features, marks = [], [], []
    digest = hashlib.sha256()
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rb") as f:
        for line in f:
            digest.update(line)
            seed, _, _, _, x, change, _, _ = json.loads(line)
            seeds.append(seed)
            features.append(x)
            marks.append(change)
    x = np.asarray(features, dtype=np.float64)
    if x.shape != (len(seeds), 21) or not np.isfinite(x).all() or not np.all(x[:, :6].sum(1) == 1):
        raise ValueError("Unexpected study-v1 features")
    return np.array(seeds), x, np.array(marks), digest.hexdigest()


def metrics(y, p):
    return dict(n=len(y), observed=float(y.mean()), predicted=float(p.mean()),
                brier=brier_score_loss(y, p), log_loss=log_loss(y, p, labels=[False, True]),
                auc=roc_auc_score(y, p) if y.min() != y.max() else None)


def train(path, dest):
    ids, x, change, digest = load(path)
    y = change > 0.01
    seeds = np.unique(ids)
    if len(seeds) < 10:
        raise ValueError("Use at least ten complete worlds for separated splits")
    # All alternatives, editions, weeks and residents of a world stay together.
    parts = np.split(seeds, [int(len(seeds)*.70), int(len(seeds)*.85)])
    tr, val, te = [np.isin(ids, part) for part in parts]
    fmt = x[:, :6].argmax(1)
    base = np.array([y[tr & (fmt == i)].mean() for i in range(6)])
    linear = LogisticRegression(max_iter=500).fit(x[tr], y[tr])
    net = MLPClassifier(hidden_layer_sizes=(24,), activation="relu", random_state=17,
                        batch_size=512, learning_rate_init=.004)
    best = float("inf")
    curve = []
    tx, ty = x[tr], y[tr]
    for epoch in range(1, 31):
        net.partial_fit(tx, ty, classes=[False, True])
        loss = log_loss(y[val], net.predict_proba(x[val])[:, 1])
        curve.append(loss)
        if loss < best:
            best, best_epoch = loss, epoch
            weights = [a.astype(np.float32) for a in [*net.coefs_, *net.intercepts_]]
    # Evaluate the float32 export, with the same feature and layer order as Rust.
    w, out, b, bias = weights
    logits = (np.maximum(0, x[te].astype(np.float32) @ w + b) @ out + bias).ravel()
    pred = (1 / (1 + np.exp(-logits))).astype(float)
    model = dict(version=VERSION, formats=FORMATS, w=w.T.tolist(), b=b.tolist(),
                 out=out.ravel().tolist(), bias=float(bias[0]), base=base.tolist())
    scores = {k: metrics(y[te], p) for k, p in {
        "overall_mean": np.full(te.sum(), y[tr].mean()),
        "format_mean": base[fmt[te]],
        "logistic": linear.predict_proba(x[te])[:, 1],
        "network": pred}.items()}
    report = dict(version=VERSION, sha256=digest, sklearn=sklearn.__version__,
                  numpy=np.__version__, epochs=curve, selected=best_epoch,
                  parameters=sum(a.size for a in weights),
                  splits={k: dict(seeds=s.tolist(), examples=int(mask.sum()))
                          for k, s, mask in zip(("train","validation","test"), parts, (tr,val,te))},
                  scores=scores, by_format={}, by_world={})
    for i, name in enumerate(FORMATS):
        subset = fmt[te] == i
        report["by_format"][name] = metrics(y[te][subset], pred[subset])
    for seed in parts[2]:
        mask = ids[te] == seed
        report["by_world"][str(seed)] = dict(
            network=metrics(y[te][mask], pred[mask])["brier"],
            baseline=metrics(y[te][mask], base[fmt[te][mask]])["brier"])
    # Separate objective. A tiny improvement and a major breakthrough count
    # equally to the classifier, so a policy needs an estimate of magnitude too.
    reg = MLPRegressor(hidden_layer_sizes=(24,), activation="relu", random_state=23,
                       batch_size=512, learning_rate_init=.003)
    history = []
    best = float("inf")
    for epoch in range(1, 31):
        reg.partial_fit(tx, change[tr])
        mse = float(np.mean((reg.predict(x[val])-change[val])**2))
        history.append(mse)
        if mse < best:
            best, chosen = mse, epoch
            reg_weights = [a.astype(np.float32) for a in [*reg.coefs_, *reg.intercepts_]]
    w, out, b, bias = reg_weights
    expected = (np.maximum(0, x[te].astype(np.float32) @ w + b) @ out + bias).ravel()
    model["gain"] = dict(w=w.T.tolist(), b=b.tolist(), out=out.ravel().tolist(), bias=float(bias[0]))
    averages = np.array([change[tr & (fmt == i)].mean() for i in range(6)])
    report["gain"] = dict(selected=chosen, epochs=history,
                          parameters=sum(a.size for a in reg_weights),
                          format_mse=float(np.mean((averages[fmt[te]]-change[te])**2)),
                          network_mse=float(np.mean((expected-change[te])**2)))
    # Golden examples for checking Rust/NumPy parity, one per format.
    fixtures = []
    for i in range(6):
        ix = np.flatnonzero(fmt[te] == i)[0]
        fixtures.append([x[te][ix].tolist(), float(pred[ix]), float(expected[ix])])
    dest.mkdir(exist_ok=True, parents=True)
    for name, data in [("study-v1",model),("evaluation",report),("fixtures",fixtures)]:
        (dest / (name + ".json")).write_text(json.dumps(data, indent=2, allow_nan=False)+"\n")
    print(json.dumps({"splits": report["splits"], "epoch": best_epoch, "scores": scores}, indent=2))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("dataset", type=Path)
    cli.add_argument("--out", type=Path, default=Path("lab/run"))
    args = cli.parse_args()
    train(args.dataset, args.out)
