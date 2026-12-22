"""Локальный выбор из уже разрешённого меню. Модуль не читает игровые миры."""
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PLAN = json.loads((HERE / "protocol.json").read_text(encoding="utf-8"))
GOALS = PLAN["goals"]
ACTIONS = ["wait", *PLAN["actions"]]
FEATURES = PLAN["actions"] + PLAN["features"]


@dataclass
class Menu:
    allowed: np.ndarray
    x: np.ndarray
    minutes: np.ndarray
    price: np.ndarray  # копейки

    def net(self, delta):
        # Нельзя научиться «зарабатывать» на пустом действии. Одинаковая
        # стоимость времени и денег для оракула, моделей и их сравнения.
        if delta.shape != (*self.allowed.shape, len(GOALS)) or not np.isfinite(delta).all():
            raise ValueError("Неверные размеры или неконечный прогноз")
        values = delta - (self.minutes / 600 + self.price / 120000)[:, :, None]
        values[~self.allowed] = -np.inf
        values[:, 0] = 0.
        return values


def encode(groups):
    """Только предложения, без результата пробы, номеров, времени мира и текста."""
    shape = len(groups), len(ACTIONS)
    x = np.zeros((*shape, len(FEATURES)))
    allowed = np.zeros(shape, dtype=bool)
    minutes = np.zeros(shape)
    price = np.zeros(shape)
    allowed[:, 0] = True
    for i, offers in enumerate(groups):
        for offer in offers:
            if set(offer) != {"action", "x", "minutes", "price_minor"}:
                raise ValueError("Нарушена схема предложения")
            j = ACTIONS.index(offer["action"])
            v = np.asarray(offer["x"])
            m, cost = offer["minutes"], offer["price_minor"]
            if (allowed[i, j] or v.shape != (len(PLAN["features"]),)
                    or v.dtype.kind not in "iuf" or not ((v >= 0) & (v <= 1)).all()
                    or type(m) is not int or not 0 < m <= 1440
                    or type(cost) is not int or not 0 <= cost < 2**63):
                raise ValueError("Недопустимое или повторное предложение")
            allowed[i, j] = True
            x[i, j, j - 1] = 1
            x[i, j, len(ACTIONS) - 1:] = v
            minutes[i, j], price[i, j] = m, cost
    return Menu(allowed, x, minutes, price)


def predict(weights, x):
    """Один линейный слой или небольшой ReLU-MLP, по выходу для каждой цели."""
    if len(weights) == 1:
        return x @ weights[0]
    w, b, out, bias = weights
    return np.maximum(x @ w + b, 0) @ out + bias


def load_weights(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if (data["version"] != PLAN["version"] or data["features"] != FEATURES
            or data["goals"] != GOALS):
        raise ValueError("Несовместимая схема весов")
    d, h, g = len(FEATURES), PLAN["fit"]["hidden"], len(GOALS)
    models = {}
    for name, shapes in {"ridge": [(d, g)], "mlp": [(d, h), (h,), (h, g), (g,)]}.items():
        weights = [np.array(w, dtype=float) for w in data[name]]
        if ([w.shape for w in weights] != shapes
                or not all(np.isfinite(w).all() for w in weights)):
            raise ValueError("Повреждённые веса")
        models[name] = weights
    return models


def choose(weights, goal, offers, *, player_turn=False):
    """Одна подсказка на готовом меню движка; не применяет действие."""
    if player_turn:
        return None
    menu = encode([offers])
    scores = menu.net(predict(weights, menu.x))
    return ACTIONS[scores[0, :, GOALS.index(goal)].argmax()]


def simple_rule(groups):
    """Приоритеты видимы; нет доступного подходящего действия — ждём."""
    choices = []
    for group in groups:
        x = dict(zip(PLAN["features"], group[0]["x"], strict=True))
        allowed = {offer["action"] for offer in group}

        def first(*names):
            return next((ACTIONS.index(a) for a in names if a in allowed), 0)

        skill = 0
        if x["energy"] >= .30 and x["fatigue"] < .70 and x["gap"] >= 1/7:
            skill = first("mentor", "practice", "book") if x["error"] > .01 else first("practice", "book")
        tired = x["energy"] < .85 or x["fatigue"] >= .12
        rest = first("sleep", "walk", "series") if tired else first("walk", "series")
        social = first("party", "invite") if x["company"] >= .18 else first("invite")
        choices.append([skill, rest, social])
    return np.array(choices)
