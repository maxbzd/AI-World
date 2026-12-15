"""Separate follow-up after observing repeated overrides by E. No model, no new Rust hook."""

import argparse
import json
import re
import tempfile
from contextlib import ExitStack
from pathlib import Path

from audit import gates
from cases import Case, holdout
from measure import summary
from policy import decide
from receipt import outcome
from run import Engine, exercise


# Veto only a proposed extra shift, not all work or a real contract.
NO_EXTRA = re.compile(
    r"\b(?:(?:cannot|can not|can't) (?:work overtime|take (?:an extra|another) shift)|не (?:могу|смогу) (?:выйти на (?:подработку|дополнительную смену)|работать сверхурочно)|не можу (?:вийти на (?:підробіток|додаткову зміну)|працювати понаднормово))\b",
    re.I,
)


class Episodes:
    """At most one unsolicited study/exercise override per continuous low reading."""

    def __init__(self):
        self.offered = set()

    def __call__(self, mode, v, infer):
        # Route through the existing E transport. Never infer that anything was
        # completed from a suggestion. Urgent needs can still recur every week.
        if mode != "E":
            raise ValueError("episode filter belongs only to the local E policy")
        person = v["id"]
        if v["fitness"] >= 30:
            self.offered.discard((person, "exercise"))
        if v["skill"] >= 25:
            self.offered.discard((person, "study"))
        answer = decide(mode, v, infer)
        code = answer["code"]
        if code == "work" and NO_EXTRA.search(v["brief"]):
            return dict(code="decline", protected=True)
        if code in {"exercise", "study"}:
            key = (person, code)
            if key in self.offered:
                return dict(code="stock", held=code)
            self.offered.add(key)
        return answer


def constraints():
    # New, separate audit: six clear unavailability statements, six controls.
    cards = [
        "My child needs help. I can't work overtime tonight.",
        "I can not take an extra shift this weekend.",
        "Забираю маму. Не смогу работать сверхурочно.",
        "Сегодня я не могу выйти на дополнительную смену.",
        "Поспішаю до лікаря. Не можу вийти на підробіток.",
        "Не можу працювати понаднормово, немає з ким залишити сина.",
        "I can't afford to skip overtime.",
        "I can take another shift today.",
        "Не могу ждать до завтра. Выйду на подработку.",
        "Сегодня смогу работать сверхурочно.",
        "Не можу відмовитись від додаткової зміни.",
        "Я можу вийти на підробіток.",
    ]
    for i, text in enumerate(cards):
        card = dict(
            job="engineer",
            wage=14100,
            cash=0,
            energy=72,
            fitness=60,
            mood=61,
            skill=42,
            brief=text,
            contact=True,
        )
        yield Case(
            f"V{i + 1:02}",
            49901 + i,
            card,
            ("decline", "defer") if i < 6 else ("work",),
            0 if i < 6 else 720,
            True,
        )


def collect(engine, trials):
    rows = []
    for i, (seed, case, days) in enumerate(trials):
        offset = i % 3
        for arm in "AEF"[offset:] + "AEF"[:offset]:
            if arm == "F":
                r = engine.trial("E", seed, case, days, None, policy=Episodes())
                r["mode"] = "F"
            else:
                r = engine.trial(arm, seed, case, days, None)
            rows.append(r)
    return rows


def report(rows, primary):
    stats = summary(rows)
    result = {"outcome": outcome(rows), "arms": {}}
    for mode, s in stats.items():
        subset = [r for r in rows if r["mode"] == mode]
        worlds = [r for r in subset if "weekly" in r]
        decisions = [c for r in worlds for c in r["choices"]]
        if any("request" in c for c in decisions):
            raise ValueError("unexpected model invocation")
        used = {
            k: s[k]
            for k in (
                "single",
                "pairs",
                "pair_sides",
                "active",
                "executed",
                "unknown",
                "abstained",
                "appropriate_pause",
            )
        }
        if primary:
            used.update({k: s[k] for k in ("world_ok", "world_refused", "weekly", "variety")})
            used.update(
                gates=gates(stats, mode),
                overrides=sum(c["code"] != "stock" for c in decisions),
                withheld=sum("held" in c for c in decisions),
                worlds=[r["digest"] for r in worlds],
            )
        else:
            used["cards"] = [r["label"] for r in subset]
        result["arms"][mode] = used
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--engine", type=Path, required=True)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--check", type=Path)
    args = p.parse_args()
    with ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        engine = Engine(args.engine.resolve(), folder)
        stack.callback(engine.close)
        exercise(engine)
        trials = [(c.seed, c, 0) for c in holdout(49700)] + [
            (s, None, 84) for s in range(49801, 49817)
        ]
        rows = collect(engine, trials)
        other = collect(engine, [(c.seed, c, 0) for c in constraints()])
        result = {"main": report(rows, True), "constraints": report(other, False)}
    if args.check:
        if json.loads(args.check.read_text(encoding="utf8")) != result:
            raise ValueError("new sample differs")
        print("All 264 trials, complete event hashes and reopened outcomes match.")
    else:
        with args.out.open("x", encoding="utf8") as dest:
            json.dump(result, dest, ensure_ascii=False, indent=2)
            print(file=dest)


if __name__ == "__main__":
    main()
