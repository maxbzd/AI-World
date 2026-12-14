"""Механические, проверяемые критерии. Не пытаемся ранжировать литературный стиль."""

import re

from .cards import MIRROR, TURNS, Invalid, leaves, materialize
from .text_checks import START, matches, money_issues, normalize, profile_issues, question_about, strings

YEAR = re.compile(r"\b[12]\d{3}\b")
GROUPS = {
    "headline": ("portrait.headline",),
    "essence": ("portrait.essence",),
    "biography": ("portrait.biography",),
    "appearance": ("portrait.appearance.",),
    "character": ("portrait.mind.", "portrait.personality."),
    "daily": ("portrait.daily_life.", "portrait.goals."),
}


def facts(labels, card):
    """Пары (название проверки, выполнено). Остальное проверяется независимо."""
    for path, want in labels.get("equal", {}).items():
        got = card.get(path)
        if path == "name" and isinstance(got, str):
            got, want = normalize(got), normalize(want)
        yield "fact:" + path, path in card and got == want
    for path, cap in labels.get("max", {}).items():
        yield "budget:" + path, path in card and card[path] <= cap
    for path, cues in labels.get("contains", {}).items():
        lines = strings(card.get(path))
        if path == "portrait.relationships.family_members":
            # «Брат Иван и сосед Остап» не сообщает, что Остап брат.
            lines = [item for line in lines for item in re.split(r";|\s+(?:и|і|та|а)\s+", line)]
        yield "detail:" + path, any(
            all(matches(line, cue, affirmative=True) for cue in cues) for line in lines
        )
    for year, cue in labels.get("years", {}).items():
        events = [line for line in card.get(TURNS, []) if matches(line, cue)]
        yield "event:" + year, bool(events) and all(
            YEAR.findall(line) == [year] and matches(line, cue, affirmative=True) for line in events
        )


def consistency(card, labels, reply):
    for name, text in (("bio", card["portrait.biography"]), ("essence", card["portrait.essence"]),
                       ("reply", reply)):
        yield from (name + ":" + kind for kind in profile_issues(text, card))
    for entry in card[TURNS]:
        if any(not START - card["age"] - 1 <= int(y) <= START for y in YEAR.findall(entry)):
            yield "history:chronology"
            break
    if not any(v > 0 for p, v in card.items() if p.startswith("languages.")):
        yield "languages:empty"
    if card["profession"] is None and card["wage"]:
        yield "wage:no_profession"
    unclear = labels.get("unclear", ())
    for path, value in (card | {"reply": reply}).items():
        if path == "reply" or path.startswith("portrait."):
            for text in strings(value):
                yield from money_issues(text, card, unclear)


def generation(card, before, message):
    def signature(s):
        return " ".join(re.findall(r"\w+", normalize(s)))

    previous = {signature(s) for value in before.values() for s in strings(value)}
    prompt = signature(message)
    options = {}
    for group, prefixes in GROUPS.items():
        options[group] = []
        minimum = {"biography": 120, "essence": 40}.get(group, 0)
        candidates = (
            normalize(s) for path in sorted(card) if path.startswith(prefixes)
            for s in strings(card[path])
        )
        for value in candidates:
            key = signature(value)
            if (key in previous or key in prompt or prompt in key
                    or len(value.encode("utf-8")) < minimum
                    or len(set(re.findall(r"[^\W\d_]{2,}", value))) < 3
                    or key in {"нет данных о персонаже", "пока нет данных",
                               "поки немає даних", "ничего не известно"}):
                continue
            options[group].append(key)

    # Одну фразу нельзя засчитать дважды. Если она подходит двум блокам,
    # сначала попробуем найти первому другую, чтобы порядок полей не влиял на зачёт.
    owner = {}

    def assign(group, visited):
        for key in options[group]:
            if key in visited:
                continue
            visited.add(key)
            if key not in owner or assign(owner[key], visited):
                owner[key] = group
                return True
        return False

    return ["generation:" + group for group in GROUPS if not assign(group, set())]


def evaluate(case, row):
    labels = case.labels
    creation = case.mode == "create"
    result = {
        "id": case.id, "family": case.family, "lang": case.lang, "split": case.split,
        "mode": case.mode, "channel": case.channel, "ok": False, "schema": False,
        "changed": None, "facts": 0, "total": len(list(facts(labels, {}))),
        "blocks": 0 if creation else None, "errors": [],
    }
    try:
        card = leaves(materialize(case.before, row, case.locked))
    except Invalid as exc:
        result["errors"].append(str(exc))
        return result
    result["schema"] = True
    before = leaves(case.before)
    absent = object()
    changed = {
        path for path in before.keys() | card.keys()
        if path != MIRROR and card.get(path, absent) != before.get(path, absent)
    }
    result["changed"] = len(changed)
    errors = result["errors"]
    for label, passed in facts(labels, card):
        if passed:
            result["facts"] += 1
        else:
            errors.append(label)
    for path in sorted(changed):
        if path in case.locked:
            errors.append("locked:" + path)
        elif path in labels.get("unclear", []):
            errors.append("unclear:" + path)
        elif not creation and path not in case.required:
            errors.append("unexpected:" + path)
    reply = row.get("reply", "")
    for cue in labels.get("ban", []):
        for path in sorted(card):
            if path.startswith("portrait.") and matches(card[path], cue):
                errors.append("forbidden:" + path)
        if matches(reply, cue, affirmative=True):
            errors.append("forbidden:reply")
    if "ask" in labels and not question_about(reply, labels["ask"]):
        errors.append("clarification:question")
    errors.extend(consistency(card, labels, reply))
    if creation:
        if not changed:
            errors.append("generation:copied")
        if "name" not in changed:
            errors.append("generation:name")
        missing = generation(card, before, case.message)
        result["blocks"] = len(GROUPS) - len(missing)
        errors.extend(missing)
    result["errors"] = list(dict.fromkeys(errors))
    result["ok"] = not errors
    return result
