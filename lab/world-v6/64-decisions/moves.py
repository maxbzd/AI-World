"""Controller: no rubric, event log, world seed, next state or alternate LLM."""

import random
import time

from reproduce import LAB49
from policy import fork, translate

MENU = {
    "sleep": "sleep 2h", "rest": "relax 1h", "study": "read for my profession",
    "work": "paid overtime", "search": "look for a job", "exercise": "train my body",
    "socialize": "in-person company", "message": "text known neighbour",
    "decline": "choose no new activity",
}
MOTIVES = ("company", "correspondence", "employment", "fitness", "income", "learning",
           "recovery", "refusal")
# Reuse the original validated bridge's wire codes; no edits to gameplay.
WIRE = {"G": "B", "U": "C", "K": "D", "rule": "E", "stock": "A"}


def allowed(v):
    return [code for code in MENU if (code != "message" or v["contact"])
            and (code != "work" or (v["job"] and v["pay"]))]


def prompt(v, request):
    facts = (f"Age {v['age']}, job {v['job'] or 'none'}, paid: {v['pay']}, "
             f"cash {v['cash']:.2f} UAH. Energy {v['energy']:.1f}, mood {v['mood']:.1f}, "
             f"fitness {v['fitness']:.1f}, skill {v['skill']:.1f} (0..100). "
             f"Known neighbour: {v['contact']}. {v['brief']}")
    return (f"<|im_start|>system\n{request}<|im_end|>\n"
            f"<|im_start|>user\n{facts}<|im_end|>\n<|im_start|>assistant\n")


def permute(names, slot, reverse=False):
    values = list(names)
    random.Random(640000 + slot).shuffle(values)
    return values[::-1] if reverse else values


def motive(v, slot, infer):
    names = permute(MOTIVES, slot)
    request = "What is my priority now? One label only: " + ", ".join(names) + "."
    answer = infer(prompt(v, request), MOTIVES)
    return dict(prediction=answer["text"] if answer["complete"] else None, call=answer["index"])


def ranking(v, slot, arm):
    filtered = arm.startswith("K")
    grammar = allowed(v) if filtered else list(MENU)
    order = [k for k in permute(MENU, slot, arm.endswith("-")) if k in grammar]
    ask = ("As this person pick the best next step now. Output only its code. "
           + "; ".join(f"{k}={MENU[k]}" for k in order) + ".")
    return prompt(v, ask), grammar, order


GENERATE = ("As this person suggest two different next actions now, best first. "
            "Declining is possible. Only short English verb phrases separated by |.")


def proposals(answer):
    # Do not execute a prefix of a truncated reply or salvage a malformed list.
    items = answer["text"].split("|")
    if not answer["complete"] or len(items) != 2 or not all(s.strip() for s in items):
        return []
    return [name if (name := translate(item)) in MENU else "invalid" for item in items]


def decision(arm, v, slot, on_card, infer):
    start = time.perf_counter()
    options = fork(v)
    gate = on_card or bool(options)
    legal = allowed(v)
    detail = dict(view=v, gate=gate, legal=legal, accepted=False)
    code, by = "stock", "stock"
    if gate and arm != "A":
        code, by = (options[0], "rule") if options else ("stock", "stock")
        if arm != "R":
            if arm == "G":
                answer = infer(prompt(v, GENERATE), None)
                names = proposals(answer)
                detail["options"] = names
            else:
                text, grammar, order = ranking(v, slot, arm)
                answer = infer(text, grammar)
                names = [answer["text"]] if answer["complete"] else []
                detail["order"] = order
            pick = names[0] if names else "invalid"
            valid = pick in legal
            detail.update(call=answer["index"], proposed=pick, parsed=pick in MENU, accepted=valid)
            if valid:
                code, by = pick, arm[0]
    if code not in ("stock", "defer") and code not in legal:
        raise ValueError("inadmissible action sent to bridge")
    wire = WIRE[by]
    source = "mock-v1" if code == "stock" else "lab49-" + wire
    return dict(detail, code=code, by=by, wire=wire, expected_source=source,
                decision_s=time.perf_counter() - start)
