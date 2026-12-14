"""Тренировка только на train/validation и оценка замороженного прогноза."""
import hashlib
import json

import numpy as np

from experiment import Dataset, dump, evaluate, independent, learning_curves, paired
from model import ACTIONS, GOALS, HERE, PLAN, load_weights
from model_v2 import INVITE, SCHEMA, STRUCT, V2, load_v2, scores, sigmoid, visible


class ContextDataset(Dataset):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        hard = self.visible.exact & self.menu.allowed[:, :, None]
        # Защита от рассинхронизации при будущей замене правил движка.
        np.testing.assert_allclose(self.visible.anchor[hard], self.delta[hard], atol=1e-5, rtol=0)
        inv = self.menu.allowed[:, INVITE]
        np.testing.assert_array_equal(self.delta[inv, INVITE, 2],
                                      STRUCT["invite_gain_if_accepted"] * ~self.declined[inv, INVITE])

    def encode_groups(self, groups):
        self.offers = groups
        self.visible = visible(groups)
        return self.visible.menu, self.visible.groups

    def invitations(self):
        mask = self.menu.allowed[:, INVITE]
        return self.visible.logistic[mask], (~self.declined[mask, INVITE]).astype(float)


def train_invite(x, y):
    """Логистическая регрессия на фактических ответах, с регуляризацией L2."""
    if not len(y):
        raise ValueError("нет приглашений для обучения")
    prior = (1. + y.sum()) / (2. + len(y))
    theta = np.zeros(x.shape[1])
    theta[0] = np.log(prior / (1 - prior))
    cfg = V2["fit"]
    l2 = np.eye(x.shape[1]) * cfg["logistic_l2"]
    for _ in range(cfg["logistic_steps"]):
        p = sigmoid(x @ theta)
        hessian = (x.T * (p * (1 - p))) @ x + l2
        theta -= np.linalg.solve(hessian, x.T @ (p - y) + l2 @ theta)
    return theta, float(prior)


def taken(matrix, score):
    return np.take_along_axis(matrix, score.argmax(axis=1)[:, None, :], axis=1)[:, 0]


def fit_v2(train, validation, out):
    independent(train, validation)
    theta, prior = train_invite(*train.invitations())
    val_acceptance = invitation_brier(validation, sigmoid(validation.visible.logistic @ theta), prior)
    gain = float((val_acceptance[1] - val_acceptance[0]).mean())
    personalize = gain >= V2["fit"]["acceptance_personalization_min_validation_brier_gain"]
    mask = train.menu.allowed.copy()
    mask[:, 0] = False
    x, y = train.visible.x[mask], train.delta[mask]
    curve, best = [], np.inf
    for mlp in learning_curves(x, y, V2["fit"]):
        w = dict(mlp=mlp, invite=theta, train_acceptance_prior=prior, personalize=personalize)
        predicted, _ = scores(validation.visible, w)
        regret = float(validation.world_means(validation.oracle - taken(validation.net, predicted)).mean())
        curve.append(regret)
        if regret < best:
            best, chosen = regret, w

    path = out / "weights_v2.json"
    dump(path, {
        "version": V2["version"], "features": SCHEMA, "goals": GOALS,
        "invite_features": ["bias", *V2["context"][3:]],
        "mlp": [w.tolist() for w in chosen["mlp"]], "invite": theta.tolist(),
        "train_acceptance_prior": prior, "personalize": personalize,
    })
    loaded = load_v2(path)
    for before, after in zip(scores(validation.visible, chosen), scores(validation.visible, loaded), strict=True):
        np.testing.assert_array_equal(before, after)
    fixtures = []
    for offers in validation.offers[:3]:
        v = visible([offers])
        net, p = scores(v, loaded)
        guard, _ = scores(v, loaded, guard=STRUCT["guard_refusal_penalty"])
        fixtures.append({
            "offers": offers, "p_accept": float(p[0]) if v.menu.allowed[0, INVITE] else None,
            "net": {a: net[0, j].tolist() for j, a in enumerate(ACTIONS) if v.menu.allowed[0, j]},
            "selected": [ACTIONS[j] for j in net[0].argmax(axis=0)],
            "guarded": [ACTIONS[j] for j in guard[0].argmax(axis=0)],
        })
    dump(out / "fixtures_v2.json", fixtures)
    return {
        "mlp_validation_regret": curve, "selected_epoch": int(np.argmin(curve)) + 1,
        "weights_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "validation_brier_gain": gain, "personalize": personalize,
    }


def reference():
    path = HERE / "weights.json"
    if hashlib.sha256(path.read_bytes()).hexdigest() != V2["reference_weights_sha256"]:
        raise ValueError("Исходный эталон v1 изменён")
    return load_weights(path)


def invitation_brier(data, p, prior):
    allowed = data.menu.allowed[:, INVITE]
    yes = ~data.declined[:, INVITE]
    # Вес мира не зависит от количества приглашений. Без приглашений в мире
    # калибровка не определена: такие миры исключаются только из этой метрики.
    available = data.world_means(allowed.astype(float))
    brier = lambda prediction: data.world_means(np.where(allowed, (prediction - yes) ** 2, 0.))
    ok = available > 0
    if not ok.any():
        raise ValueError("Серия без допустимых приглашений")
    return brier(p)[ok] / available[ok], brier(prior)[ok] / available[ok]


def acceptance(data, weights, draws):
    p = sigmoid(data.visible.logistic @ weights["invite"])
    prior = weights["train_acceptance_prior"]
    trained, flat = invitation_brier(data, p, prior)
    count = len(trained)
    cfg = V2["bootstrap"]
    if count != len(data.counts):
        draws = np.random.default_rng(cfg["seed"]).integers(count, size=(cfg["samples"], count))
    allowed, yes = data.menu.allowed[:, INVITE], ~data.declined[:, INVITE]
    reliability = []
    for lo, hi in zip([0., .5, .6, .7, .8], [.5, .6, .7, .8, 1.]):
        rows = allowed & (lo <= p) & (p < hi)
        if rows.any():
            reliability.append({"range": [lo, hi], "n": int(rows.sum()),
                                "mean_prediction": float(p[rows].mean()),
                                "accepted": float(yes[rows].mean())})
    return {"worlds": count, "offers": int(allowed.sum()), "train_prior": prior,
            "uses_logistic_for_ranking": weights["personalize"], "brier": paired(trained, draws), "flat_prior_brier": paired(flat, draws),
            "brier_difference": paired(trained - flat, draws), "reliability": reliability}


def compare(data, frozen, old):
    hybrid, probability = scores(data.visible, frozen)
    guard, _ = scores(data.visible, frozen, guard=STRUCT["guard_refusal_penalty"])
    baseline = data.predictions(old["mlp"])
    report = evaluate(data, old, extra_scores={"hybrid": hybrid, "guarded": guard})
    # Контрасты по теоретическому одному и тому же дереву альтернатив.
    n = len(data.counts)
    cfg = V2["bootstrap"]
    draws = np.random.default_rng(cfg["seed"]).integers(n, size=(cfg["samples"], n))
    differences = {}
    for name, ref, candidate in [("hybrid_minus_v1", baseline, hybrid),
                                 ("guarded_minus_hybrid", hybrid, guard)]:
        world = data.world_means(taken(data.net, ref) - taken(data.net, candidate))
        differences[name] = {"mean": paired(world.mean(axis=1), draws),
                             **{g: paired(world[:, i], draws) for i, g in enumerate(GOALS)}}

    irrelevant = {}
    worst = []
    relevant = data.visible.x[:, :, -1] > .5
    for name, score in [("mlp_v1", baseline), ("hybrid", hybrid), ("guarded", guard)]:
        chosen = score.argmax(axis=1)
        skill = chosen[:, 0]
        nonwait = skill != 0
        off_topic = nonwait & ~relevant[np.arange(len(skill)), skill]
        irrelevant[name] = {"off_topic": int(off_topic.sum()), "nonwaiting": int(nonwait.sum())}
        if name == "hybrid":
            actual = taken(data.net, score)
            for g, goal in enumerate(GOALS):
                i = int((data.oracle[:, g] - actual[:, g]).argmax())
                j = chosen[i, g]
                worst.append({"goal": goal, "key": data.keys[i], "action": ACTIONS[j],
                              "best": ACTIONS[data.net[i, :, g].argmax()],
                              "regret": float(data.oracle[i, g] - actual[i, g]),
                              "accept_probability": float(probability[i]) if j == INVITE else None})

    return {"policies": report["policies"], "contrasts": differences,
            "criterion_met": differences["hybrid_minus_v1"]["mean"][2] < 0,
            "off_topic_skill": irrelevant, "hybrid_worst": worst,
            "acceptance": acceptance(data, frozen, draws)}
