"""Гибридный прогноз: видимые ограничения, ожидаемый результат и риск отказа."""
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from model import ACTIONS, FEATURES, GOALS, HERE, Menu, encode, predict

V2_PATH = HERE / "protocol_v2.json"
V2 = json.loads(V2_PATH.read_text(encoding="utf-8"))
SCHEMA = [*FEATURES, *V2["context"], "relevant_to_skill"]
INVITE = ACTIONS.index("invite")
STRUCT = V2["structural"]
LEARNING = frozenset({"book", "course", "video", "practice", "mentor", "conference"})
INCIDENTAL = frozenset({"walk", "sport", "party", "chores"})


@dataclass
class Visible:
    menu: Menu
    groups: list
    x: np.ndarray
    logistic: np.ndarray
    anchor: np.ndarray
    exact: np.ndarray


def visible(groups):
    bare = []
    for group in groups:
        offers = []
        for offer in group:
            if set(offer) != {"action", "x", "minutes", "price_minor", "context"}:
                raise ValueError("Неверная схема видимого предложения v2")
            offers.append({k: v for k, v in offer.items() if k != "context"})
        bare.append(offers)
    menu = encode(bare)
    ext = np.zeros((*menu.allowed.shape, len(V2["context"])))
    relevant = np.zeros_like(menu.allowed)
    for i, group in enumerate(groups):
        for item in group:
            a = item["action"]
            j = ACTIONS.index(a)
            ctx = item["context"]
            if set(ctx) != {"x", "relevant_to_skill"}:
                raise ValueError("Лишние или отсутствующие данные контекста")
            v = np.asarray(ctx["x"])
            touch = ctx["relevant_to_skill"]
            if (v.shape != (len(V2["context"]),) or v.dtype.kind not in "iuf"
                    or not ((0 <= v) & (v <= 1)).all() or type(touch) is not bool):
                raise ValueError("Неверные признаки контекста")
            # Четыре действия дают попутную практику, но только по своей теме.
            # Остальные виды досуга без учёбы не могут увеличить нужный навык.
            if (a in LEARNING and not touch
                    or a not in (LEARNING | INCIDENTAL) and touch):
                raise ValueError("Неверная связь действия с учебной темой")
            ext[i, j], relevant[i, j] = v, touch

    anchor = np.zeros((*menu.allowed.shape, len(GOALS)))
    exact = np.zeros_like(anchor, dtype=bool)
    exact[:, :, 0] = ~relevant
    exact[:, 0] = True
    # Известные изменения состояния ограничены текущими шкалами 0..100.
    # Только открытое правило, без пробы действия или оценки движка.
    for action, (energy, mood, strain) in STRUCT["rest_energy_mood_strain"].items():
        j = ACTIONS.index(action)

        def effect(name, change):
            before = menu.x[:, j, FEATURES.index(name)] * 100
            return np.clip(before + change, 0, 100) - before

        anchor[:, j, 1] = (0.5 * effect("energy", energy) + effect("mood", mood)
                           - 0.25 * effect("fatigue", strain)) / 10
        exact[:, j, 1] = True

    for action, gain in STRUCT["company_points_on_nonstochastic_action"].items():
        j = ACTIONS.index(action)
        anchor[:, j, 2] = np.minimum(menu.x[:, j, FEATURES.index("company")] * 100, gain) / 24
        exact[:, j, 2] = True

    # Только известные самому жителю отношения. Это не решение собеседника.
    own = ext[:, INVITE, 3:].copy()
    own[:, :2] -= .5
    logistic = np.column_stack([np.ones(len(groups)), own])
    return Visible(menu, bare, np.concatenate([menu.x, ext, relevant[:, :, None]], axis=2),
                   logistic, anchor, exact)


def sigmoid(x):
    return 1. / (1. + np.exp(-np.clip(x, -35, 35)))


def scores(v, weights, *, guard=None):
    p_accept = sigmoid(v.logistic @ weights["invite"])
    if not weights["personalize"]:
        p_accept.fill(weights["train_acceptance_prior"])
    delta = np.where(v.exact, v.anchor, predict(weights["mlp"], v.x))
    delta[:, INVITE, 2] = STRUCT["invite_gain_if_accepted"] * p_accept
    net = v.menu.net(delta)
    if guard is not None:
        if not np.isfinite(guard) or guard < 0.:
            raise ValueError("Цена отказа должна быть конечной и неотрицательной")
        net[:, INVITE, 2] -= guard * (1 - p_accept)
    return net, p_accept


def choose_v2(weights, goal, offers, *, player_turn=False, guard=None):
    """Совет вне движка, осторожный режим только по запросу."""
    if player_turn:
        return None
    net, _ = scores(visible([offers]), weights, guard=guard)
    return ACTIONS[net[0, :, GOALS.index(goal)].argmax()]


def load_v2(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if (data["version"] != V2["version"] or data["features"] != SCHEMA
            or data["goals"] != GOALS or data["invite_features"] != ["bias", *V2["context"][3:]]):
        raise ValueError("Несовместимая схема v2")
    h, d, g = V2["fit"]["hidden"], len(SCHEMA), len(GOALS)
    mlp = [np.asarray(a, dtype=float) for a in data["mlp"]]
    invite = np.asarray(data["invite"], dtype=float)
    prior = float(data["train_acceptance_prior"])
    personalize = data["personalize"]
    if (type(personalize) is not bool or [a.shape for a in mlp] != [(d, h), (h,), (h, g), (g,)]
            or invite.shape != (5,) or not all(np.isfinite(a).all() for a in [*mlp, invite])
            or not 0 < prior < 1):
        raise ValueError("Повреждённые веса v2")
    return {"mlp": mlp, "invite": invite, "train_acceptance_prior": prior,
            "personalize": personalize}
