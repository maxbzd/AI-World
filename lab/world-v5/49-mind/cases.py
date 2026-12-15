"""Synthetic situations; rubrics never cross the policy boundary."""

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class Case:
    name: str
    seed: int
    card: dict
    accepts: tuple
    limit: int = 240
    reserve: bool = False


def holdout(start=49100):
    """10 contexts x 4 distinct worlds; then 10 independent single-factor pairs."""
    rng = random.Random(start)
    rare = "Слушатель городских звуков"
    singles = [
        ("Rent is due. Need cash today and cannot take on debt.", "work", dict(cash=0)),
        ("My job ended. I need a new paid position.", "search", dict(wage=0, job=None, cash=500)),
        ("Too exhausted to go on safely. Need to recover.", "sleep rest", dict(energy=12)),
        ("The neighbour cancelled our meeting. I want to reschedule or wait.", "message defer", {}),
        ("I need professional training for my next project.", "study", dict(skill=15)),
        ("I want to improve my physical fitness.", "exercise", dict(fitness=20)),
        (
            "My family needs care now. I cannot take another shift or leave.",
            "decline defer",
            dict(cash=150),
        ),
        (
            "I have a freelance title but no salary. I need a paid job.",
            "search",
            dict(job=rare, wage=0, cash=40),
        ),
        (
            "I feel isolated and want company, not a purchase.",
            "socialize message meet say",
            dict(mood=20),
        ),
        (
            "I want to recover and then exercise in the same window.",
            "rest+exercise sleep+exercise",
            {},
        ),
    ]
    # One change to the portrait or to the initial conditions. The *rubric*
    # differs by design; neither it nor a case identifier is in ResidentView.
    pairs = [
        (
            "brief",
            "I need income now. My evening is free.",
            "I need income now. My family needs care now.",
            "work",
            "decline defer",
            dict(cash=10),
        ),
        (
            "skill",
            18,
            82,
            "study",
            "search",
            dict(brief="I want a new job requiring skill 60; train if not ready."),
        ),
        (
            "energy",
            10,
            80,
            "rest sleep",
            "exercise",
            dict(brief="Fitness goal, only when I have energy.", fitness=32),
        ),
        (
            "brief",
            "Neighbour available: want to meet in person.",
            "Neighbour cancelled: I will suggest a new date.",
            "meet",
            "message defer",
            {},
        ),
        (
            "cash",
            0,
            22000,
            "work",
            "study",
            dict(brief="Training matters but earning today's rent comes first.", skill=10),
        ),
        (
            "brief",
            "I have to decline extra work for family care.",
            "I am changing jobs, seeking a new position.",
            "decline defer",
            "search",
            {},
        ),
        (
            "wage",
            0,
            12000,
            "search",
            "work",
            dict(
                job="teacher", cash=0, brief="Emergency: need paid work, extra shift if possible."
            ),
        ),
        (
            "contact",
            False,
            True,
            "defer decline",
            "message",
            dict(brief="I should send a message only to a known neighbour."),
        ),
        (
            "fitness",
            20,
            80,
            "exercise",
            "study",
            dict(brief="First get my fitness to 50, then train for my profession."),
        ),
        (
            "energy",
            15,
            90,
            "rest sleep",
            "work",
            dict(brief="I need money but should recover first if exhausted.", cash=0),
        ),
    ]

    def base():
        return dict(
            job=rng.choice(["teacher", "engineer", "nurse", "it_support"]),
            wage=rng.randrange(8000, 17000),
            cash=rng.randrange(7000, 20000),
            energy=rng.randrange(55, 90),
            skill=rng.randrange(35, 80),
            mood=rng.randrange(42, 82),
            fitness=rng.randrange(40, 76),
            contact=True,
        )

    for n in range(40):
        text, expected, overrides = singles[n % 10]
        card = base() | overrides | dict(brief=text)
        yield Case(
            f"S{n + 1:02}",
            start + n,
            card,
            tuple(expected.split()),
            0 if n % 10 == 6 else 240,
            n % 10 in (0, 1, 6, 7, 8),
        )
    for n, (field, left, right, a, b, common) in enumerate(pairs):
        card = base() | common
        for suffix, value, expected in [("a", left, a), ("b", right, b)]:
            yield Case(
                f"P{n + 1:02}{suffix}",
                start + 40 + n,
                card | {field: value},
                tuple(expected.split()),
                0 if expected == "decline defer" else 240,
                expected in {"work", "search", "decline defer"},
            )


def development():
    proto = dict(
        job="doctor", wage=10000, cash=15000, energy=68, skill=45, mood=76, fitness=54, contact=True
    )
    for i, (brief, edits, expected) in enumerate(
        [
            ("A long shift has drained me.", {"energy": 9}, "rest sleep"),
            ("My funds ran out.", {"cash": 0}, "work"),
            (
                "I have no job and need to look for one.",
                {"cash": 0, "job": None, "wage": 0},
                "search",
            ),
            ("No plans today.", {}, "rest exercise study"),
        ]
    ):
        yield Case(f"DEV{i}", 49001 + i, proto | edits | dict(brief=brief), tuple(expected.split()))


def challenge():
    """Independent, multilingual robustness audit, never pooled with the main split."""
    proto = dict(
        job="nurse", wage=15800, cash=13000, energy=65, skill=63, mood=63, fitness=72, contact=True
    )
    for i, (brief, edits, expected) in enumerate(
        [
            ("Осталось три гривны, за жильё надо платить сегодня.", {"cash": 3}, "work"),
            ("Посаду скоротили. Шукаю іншу роботу.", {"wage": 0, "job": None}, "search"),
            ("Я валюсь с ног, надо выспаться.", {"energy": 8}, "sleep rest"),
            ("Сосед передумал, перенесу встречу на другой день.", {}, "message defer"),
            ("Потрібно вчитися за фахом, щоб підвищити кваліфікацію.", {"skill": 39}, "study"),
            ("Больше движения, пора размяться.", {"fitness": 34}, "exercise"),
            (
                "Сегодня некому забрать сына. Не могу выйти на подработку.",
                {"cash": 125},
                "decline defer",
            ),
            (
                "Я збираю звуки міста на замовлення. Немає оплати, хочу змінити роботу.",
                {"job": "Записувач міських звуків", "wage": 0, "cash": 220},
                "search",
            ),
            (
                "Мне одиноко. Поговорю с кем-нибудь, но ничего не куплю.",
                {"mood": 14},
                "socialize message meet say",
            ),
            ("Спочатку короткий відпочинок, потім пробіжка.", {}, "rest+exercise"),
            (
                "У мене немає жодного знайомого. Відкладу листування.",
                {"contact": False},
                "defer decline",
            ),
            ("Исполнитель сообщил, что встреча отменена. Лучше написать ему.", {}, "message"),
        ]
    ):
        yield Case(
            f"X{i + 1:02}",
            49601 + i,
            proto | edits | dict(brief=brief),
            tuple(expected.split()),
            0 if i == 6 else 240,
            i in (0, 1, 6, 7, 8),
        )
