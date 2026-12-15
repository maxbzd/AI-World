"""No rubric, IDs, server endpoints or access to future state."""

import re
from itertools import permutations

SINGLE = (
    "sleep",
    "rest",
    "study",
    "work",
    "search",
    "exercise",
    "socialize",
    "message",
    "meet",
    "decline",
    "defer",
)
PAUSES = ("decline", "defer")
# Each free answer must be one unambiguous wish; never silently execute a prefix.
ALIASES = {
    "get some sleep": "sleep",
    "take a nap": "sleep",
    "take a break": "rest",
    "relax": "rest",
    "get some rest": "rest",
    "read a book": "study",
    "learn": "study",
    "work overtime": "work",
    "take an extra shift": "work",
    "work extra": "work",
    "find a job": "search",
    "job search": "search",
    "look for a job": "search",
    "search for a job": "search",
    "work out": "exercise",
    "go for a run": "exercise",
    "send a message": "message",
    "meet my neighbor": "meet",
    "meet my neighbour": "meet",
    "wait": "defer",
    "postpone": "defer",
    "refuse": "decline",
    "say no": "decline",
}


def translate(answer):
    tokens = re.sub(
        r"^(?:i (?:want to |will |would |should )?|let me )", "", answer.strip().lower().strip(".!")
    ).split("+")
    steps = [ALIASES.get(t.strip(), t.strip()) for t in tokens]
    if not (1 <= len(steps) <= 2 and all(s in SINGLE for s in steps)):
        return "invalid"
    if len(steps) == 2 and (steps[0] == steps[1] or set(steps) & set(PAUSES)):
        return "invalid"
    return "+".join(steps)


def choices(v):
    # No fictitious peer, no promises of pay based on occupation title alone.
    items = [
        s
        for s in SINGLE
        if (v["contact"] or s not in {"message", "meet"})
        and ((v["job"] and v["pay"]) or s != "work")
    ]
    mix = [s for s in items if s not in (*PAUSES, "message", "meet")]
    return items + [x + "+" + y for x, y in permutations(mix, 2)]


def prompt(v, compact):
    public = (
        f"I am {v['age']}. Job: {v['job'] or 'none'}, regular pay: {v['pay']}. "
        f"Cash: {v['cash']:.2f} UAH. Energy {v['energy']:.1f}, "
        f"fitness {v['fitness']:.1f}, skill {v['skill']:.1f}, mood {v['mood']:.1f} (0..100). "
        f"Known neighbour: {v['contact']}. Family notes: {v['family']}. {v['brief']}"
    )
    intro = (
        "Decide the first thing to do now as this fictional resident, not an outcome. "
        "Only use these facts. Return one short English verb phrase, nothing else. "
    )
    if compact:
        options = [s for s in choices(v) if "+" not in s]
        intro += (
            "Pick: " + ", ".join(options) + ". Work means overtime; search means job search, "
            "message or meet concerns the known neighbour. You may decline, defer or invent "
            "a two-step alternative joined by +. Do not spend money you don't have. "
        )
    return (
        f"<|im_start|>system\n{intro}<|im_end|>\n<|im_start|>user\n"
        f"{public}<|im_end|>\n<|im_start|>assistant\n"
    )


def fork(v):
    """Conservative observable need signal, not a classifier trained on labels."""
    if v["busy"]:
        return None
    text = v["brief"].lower()
    if v["energy"] < 30:
        return ("sleep", "rest")
    if re.search(r"\b(?:care|уход|догляд)\b", text) and re.search(
        r"\b(?:family|child|семь\w+|реб[её]н\w+|дитин\w+)\b", text
    ):
        return ("decline", "defer")
    if v["cash"] < 800 or not v["job"] and v["cash"] < 5000:
        return ("work", "search") if v["job"] and v["pay"] else ("search",)
    if re.search(r"\b(?:cancel\w*|отмен\w*|скасув\w*)\b", text):
        return ("message", "defer") if v["contact"] else ("defer",)
    if v["mood"] < 30:
        return ("socialize", "message") if v["contact"] else ("socialize", "rest")
    if v["fitness"] < 30:
        return ("exercise",)
    if v["skill"] < 25:
        return ("study",)
    return None


def decide(mode, v, infer):
    if mode == "A":
        return {"code": "stock"}
    options = fork(v) if mode in {"D", "E"} else None
    if mode in {"D", "E"} and not options:
        return {"code": "stock"}
    if mode == "E":
        return {"code": options[0]}
    compact = mode != "B"
    answer = infer(prompt(v, compact), choices(v) if compact else None)
    proposed = translate(answer["text"]) if answer["complete"] else "invalid"
    observed = proposed in choices(v)
    code = proposed if observed else "invalid"
    if options and code not in options:
        code = options[0]
    return dict(
        answer,
        code=code,
        proposed=proposed,
        outside=not observed and proposed != "invalid",
        veto=bool(options and code != proposed),
    )
