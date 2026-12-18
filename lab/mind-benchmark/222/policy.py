"""Frozen rule protocols. No holder, evaluator, private law, future or schedule imports."""
POLICIES = ("repair", "copy", "blind")
def choose(style, v):
    if style not in POLICIES or set(v) != {"slots","hint","last","draw"}:
        raise ValueError("unexpected input")
    hint, last, draw = v["hint"], v["last"], v["draw"]
    if style == "blind":
        return draw, "draw"
    if style == "repair" and last is not None:
        return (last[0] if last[1] else 1-last[0]), "feedback"
    if hint is not None:
        return hint, "record"
    if last is not None:
        return last[0], "copy"
    return draw, "draw"
