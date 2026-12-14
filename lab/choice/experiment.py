"""Протокол эксперимента; обучение не получает ни объектов, ни статистики test."""
import hashlib
import json
from collections import Counter
from pathlib import Path

import numpy as np

from model import ACTIONS, FEATURES, GOALS, PLAN, choose, encode, load_weights, predict, simple_rule


def canonical_bytes(path):
    """LF при проверке текстовых артефактов, даже если Git выдал CRLF."""
    return Path(path).read_bytes().replace(b"\r\n", b"\n")


def text_sha256(path):
    return hashlib.sha256(canonical_bytes(path)).hexdigest()


def dump(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2)
                          + "\n", encoding="utf-8", newline="\n")


def splits(ranges):
    if set(ranges) != {"train", "validation", "test"}:
        raise ValueError("Требуются три части")
    result = {}
    used = set()
    for name, (first, last) in ranges.items():
        seeds = range(first, last + 1)
        if not seeds or used.intersection(seeds):
            raise ValueError("Пустая часть или пересекающиеся миры")
        used.update(seeds)
        result[name] = seeds
    return result


class Dataset:
    def __init__(self, path, seeds, *, parameters=PLAN):
        raw = Path(path).read_bytes()
        worlds = [json.loads(line) for line in raw.splitlines()]
        if [w["seed"] for w in worlds] != list(seeds):
            raise ValueError("Ожидались полные миры своего диапазона в порядке seed")
        self.seeds = {w["seed"] for w in worlds}
        self.initial = {w["initial"] for w in worlds}
        self.counts = np.array([len(w["points"]) for w in worlds])
        if (len(self.seeds) != len(worlds) or len(self.initial) != len(worlds)
                or not self.counts.all()
                or len({w["pack"] for w in worlds}) != 1
                or any(w["people"] != parameters["people"] or w["weeks"] != parameters["weeks"]
                       for w in worlds)):
            raise ValueError("Повтор, пустой мир или разные параметры")
        self.keys = []
        groups, habitual = [], []
        excluded = Counter()
        n = self.counts.sum()
        self.delta = np.zeros((n, len(ACTIONS), len(GOALS)))
        self.declined = np.zeros((n, len(ACTIONS)), dtype=bool)
        for world in worlds:
            for p in world["points"]:
                i = len(groups)
                self.keys.append((world["seed"], p["resident"], p["at"]))
                offers = [c["offer"] for c in p["options"]]
                groups.append(offers)
                legal = {offer["action"] for offer in offers}
                skipped = set(p["excluded"])
                if (not p["start"] <= p["at"] < p["end"] == p["start"] + 1440
                        or legal & skipped or legal | skipped != set(PLAN["actions"])
                        or p["ordinary"] not in legal | {"wait"}
                        or len(legal - {p["ordinary"]}) < 2):
                    raise ValueError("Неполный или несогласованный набор альтернатив")
                habitual.append(ACTIONS.index(p["ordinary"]))
                excluded.update(p["excluded"].values())
                for c in p["options"]:
                    offer, outcome = c["offer"], c["result"]
                    j = ACTIONS.index(offer["action"])
                    if (offer["minutes"] > p["end"] - p["at"]
                            or type(outcome["declined"]) is not bool
                            or (outcome["declined"] and offer["action"] != "invite")
                            or np.shape(outcome["delta"]) != (len(GOALS),)):
                        raise ValueError("Несовместимый исход")
                    self.delta[i, j] = outcome["delta"]
                    self.declined[i, j] = outcome["declined"]
        if len(set(self.keys)) != n or not np.isfinite(self.delta).all():
            raise ValueError("Дубликат решения или неконечный результат")
        self.menu, self.groups = self.encode_groups(groups)
        self.net = self.menu.net(self.delta)
        self.oracle = self.net.max(axis=1)
        self.rule = simple_rule(self.groups)
        self.ordinary = np.repeat(np.array(habitual)[:, None], len(GOALS), axis=1)
        self.summary = {
            "worlds": len(worlds), "pack": worlds[0]["pack"],
            "sha256": hashlib.sha256(raw).hexdigest(), "points_per_goal": int(n),
            "actions_excluding_wait": int(self.menu.allowed[:, 1:].sum()),
            "excluded": dict(excluded), "declined_invites": int(self.declined.sum()),
            "invitations": int(self.menu.allowed[:, ACTIONS.index("invite")].sum()),
            "wait_strictly_best": (self.net[:, 1:].max(axis=1) < 0).sum(axis=0).tolist(),
        }

    def encode_groups(self, groups):
        return encode(groups), groups

    def world_means(self, values):
        starts = self.counts.cumsum() - self.counts
        return np.add.reduceat(values, starts, axis=0) / self.counts.reshape(
            (-1,) + (1,) * (values.ndim - 1))

    def predictions(self, weights):
        return self.menu.net(predict(weights, self.menu.x))


def independent(*sets):
    seen, seeds = set(), set()
    for part in sets:
        if (seeds & part.seeds or seen & part.initial
                or part.summary["pack"] != sets[0].summary["pack"]):
            raise ValueError("Пересечение исходных состояний или смена мира")
        seen.update(part.initial)
        seeds.update(part.seeds)


def learning_curves(x, y, cfg):
    """MSE трёх выходов, градиент по мини-пакетам, один запуск c фиксированным seed."""
    rng = np.random.default_rng(cfg["seed"])
    d, h, g = x.shape[1], cfg["hidden"], y.shape[1]
    w = rng.normal(0, (2 / d) ** .5, (d, h))
    b = np.zeros(h)
    out = rng.normal(0, (1 / h) ** .5, (h, g))
    bias = np.zeros(g)
    params = [w, b, out, bias]
    first = [np.zeros_like(p) for p in params]
    second = [np.zeros_like(p) for p in params]
    step = 0
    for _ in range(cfg["epochs"]):
        order = rng.permutation(len(x))
        for start in range(0, len(x), cfg["batch"]):
            batch = order[start:start + cfg["batch"]]
            features = x[batch]
            hidden = np.maximum(features @ w + b, 0)
            error = (hidden @ out + bias - y[batch]) * (2 / (len(batch) * g))
            back = (error @ out.T) * (hidden > 0)
            gradients = [features.T @ back, back.sum(axis=0), hidden.T @ error, error.sum(axis=0)]
            step += 1
            for p, m, v, grad in zip(params, first, second, gradients, strict=True):
                m[:] = .9*m + .1*grad
                v[:] = .999*v + .001*grad**2
                p -= cfg["learning_rate"] * (m / (1 - .9**step)) / (
                    np.sqrt(v / (1 - .999**step)) + 1e-8)
        yield [p.copy() for p in params]


def validation_loss(data, weights):
    selected = data.predictions(weights).argmax(axis=1)
    realized = np.take_along_axis(data.net, selected[:, None, :], axis=1)[:, 0]
    return float(data.world_means(data.oracle - realized).mean())


def fit(train, validation, directory):
    independent(train, validation)
    cfg = PLAN["fit"]
    use = train.menu.allowed.copy()
    use[:, 0] = False  # у ожидания точно известны нулевые изменения
    x, y = train.menu.x[use], train.delta[use]
    ridge = [np.linalg.solve(x.T @ x + cfg["ridge"] * np.eye(x.shape[1]), x.T @ y)]
    curve = []
    best = np.inf
    for weights in learning_curves(x, y, cfg):
        error = validation_loss(validation, weights)
        curve.append(error)
        if error < best:
            best = error
            mlp = weights
    models = {"ridge": ridge, "mlp": mlp}
    path = directory / "weights.json"
    dump(path, {
        "version": PLAN["version"], "features": FEATURES, "goals": GOALS,
        **{k: [a.tolist() for a in v] for k, v in models.items()},
    })
    loaded = load_weights(path)
    for k, weights in models.items():
        np.testing.assert_array_equal(validation.predictions(weights),
                                      validation.predictions(loaded[k]))
    fixtures = []
    for offers in validation.groups[:2]:
        menu = encode([offers])
        fixtures.append({
            "offers": offers,
            "net": {k: {a: row.tolist() for a, row in zip(
                ACTIONS, menu.net(predict(v, menu.x))[0], strict=True) if np.isfinite(row).all()}
                    for k, v in loaded.items()},
            "selected": {k: [choose(v, g, offers) for g in GOALS] for k, v in loaded.items()},
        })
    dump(directory / "fixtures.json", fixtures)
    return {
        "ridge": validation_loss(validation, ridge), "mlp": curve,
        "selected_epoch": int(np.argmin(curve)) + 1,
        "weights_sha256": text_sha256(path),
    }


def paired(values, draws):
    """Доверительный интервал по мирам, не по зависимым вариантам одного шага."""
    lo, hi = np.quantile(values[draws].mean(axis=1), [.025, .975])
    return [round(float(x), 7) for x in (values.mean(), lo, hi)]


def evaluate(data, models, *, extra_scores=None):
    cfg = PLAN["bootstrap"]
    n = len(data.counts)
    draws = np.random.default_rng(cfg["seed"]).integers(n, size=(cfg["samples"], n))
    scores = {k: data.predictions(v) for k, v in models.items()}
    if extra_scores is not None:
        for name, s in extra_scores.items():
            if (name in scores or name in {"ordinary", "random", "rule", "oracle"}
                    or s.shape != data.net.shape or np.isnan(s).any() or np.isposinf(s).any()
                    or not np.isneginf(s[~data.menu.allowed]).all() or (s[:, 0] != 0.).any()):
                raise ValueError("Несовместимый прогноз дополнительной политики")
        scores.update(extra_scores)
    policies = {
        "ordinary": data.ordinary, "random": None, "rule": data.rule,
        **{k: s.argmax(axis=1) for k, s in scores.items()},
        "oracle": data.net.argmax(axis=1),
    }
    results, regrets = {}, {}
    npoints = len(data.keys)
    for policy, chosen in policies.items():
        by_goal = {}
        world_regrets = []
        for g, goal in enumerate(GOALS):
            if chosen is None:
                # Точное ожидание равномерного выбора вместе с ожиданием хода.
                prob = data.menu.allowed / data.menu.allowed.sum(axis=1, keepdims=True)
            else:
                prob = np.eye(len(ACTIONS))[chosen[:, g]]
            if prob[~data.menu.allowed].any():
                raise ValueError("Выбрано недопустимое действие")

            def average(a):
                return data.world_means((prob * a).sum(axis=1))

            regret = average(data.oracle[:, g, None] - np.where(
                data.menu.allowed, data.net[:, :, g], 0))
            world_regrets.append(regret)
            declines = average(data.declined)
            other = np.delete(data.delta, g, axis=2)
            by_goal[goal] = {
                "regret": paired(regret, draws),
                "declined": paired(declines, draws),
                "other_worse": paired(average((other < -1e-7).any(axis=2)), draws),
                "minutes": float(average(data.menu.minutes).mean()),
                "uah": float(average(data.menu.price).mean() / 100),
                "delta": [float(average(d).mean()) for d in data.delta.transpose(2, 0, 1)],
                "action_share": {a: round(float(v), 7) for a, v in zip(
                    ACTIONS, data.world_means(prob).mean(axis=0), strict=True) if v},
            }
        regrets[policy] = np.mean(world_regrets, axis=0)
        results[policy] = {"regret": paired(regrets[policy], draws), **by_goal}

    diff = {k: paired(regrets["mlp"] - regrets[k], draws) for k in ["rule", "ridge"]}
    examples, waits = [], []
    for g, goal in enumerate(GOALS):
        # Ближайший к ожиданию вариант при строгом преимуществе пропуска.
        second = data.net[:, 1:, g].argmax(axis=1) + 1
        strict = np.flatnonzero(data.net[np.arange(npoints), second, g] < 0)
        if len(strict):
            i = int(strict[0])
            waits.append({"goal": goal, "key": data.keys[i],
                          "alternative": ACTIONS[second[i]],
                          "net": float(data.net[i, second[i], g])})
        selected = policies["mlp"][:, g]
        regret = data.oracle[:, g] - data.net[np.arange(npoints), selected, g]
        i = int(np.argmax(regret))
        if regret[i] > 0:
            j, best = selected[i], policies["oracle"][i, g]
            examples.append({
                "goal": goal, "key": data.keys[i],
                "selected": ACTIONS[j], "predicted": float(scores["mlp"][i, j, g]),
                "realized": float(data.net[i, j, g]), "declined": bool(data.declined[i, j]),
                "best": ACTIONS[best], "best_net": float(data.oracle[i, g]),
            })
    return {"policies": results, "mlp_minus": diff,
            "criterion_met": all(v[2] < 0 for v in diff.values()), "errors": examples,
            "strict_wait_examples": waits}
