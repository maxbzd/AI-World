"""Механические, проверяемые критерии. Не пытаемся ранжировать литературный стиль."""

import re
import unicodedata

from .cards import MIRROR, TURNS, Invalid, leaves, materialize

START = 2019
YEAR = re.compile(r"\b(?:18|19|20|21)\d{2}\b")
AGE = re.compile(
    r"(?:^|,\s*|\b(?:ей|ему|їй|йому|мне|мені|возраст|вік|сейчас|зараз)\s*:?\s*)"
    r"(\d{1,3})\s*(?:лет|год|года|роки|років|рік)\b", re.I
)
BORN = re.compile(r"\b(?:родился|родилась|народився|народилася|народилась)\s+(?:в|у)\s+(\d{4})\b", re.I)
MONEY = re.compile(
    r"\b(зарплат\w*|оклад\w*|накоплен\w*|сбережен\w*|заощаджен\w*|готівк\w*|на руках)"
    r"\s*[:=—–-]?\s*([$€£]?)\s*(\d+(?:[ \u00a0]\d{3})*(?:[.,]\d{1,2})?)\s*"
    r"(₴|грн\b|грив\w*|uah\b|[$€£]|евро\b|євро\b|долар\w*|доллар\w*|злот\w*|"
    r"usd\b|eur\b|pln\b|gbp\b|лир\w*|лір\w*|лари\b|ларі\b|иен\w*|єн\w*|jpy\b)?", re.I
)
# Не считаем прошлые переезды противоречием настоящему адресу.
LIVES = re.compile(r"\b(?:живет|живе|мешкає|проживает|проживає)\s+(?:в|у|во)\s+([\w-]+)")
CITY_NAMES = {
    "киеве": "kyiv", "києві": "kyiv", "львове": "lviv", "львові": "lviv",
    "одессе": "odesa", "одесі": "odesa", "варшаве": "warsaw", "варшаві": "warsaw",
    "праге": "prague", "празі": "prague", "берлине": "berlin", "берліні": "berlin",
    "лондоне": "london", "лондоні": "london", "стамбуле": "istanbul", "стамбулі": "istanbul",
    "тбилиси": "tbilisi", "тбілісі": "tbilisi", "токио": "tokyo", "токіо": "tokyo",
    "нью-йорке": "new_york", "нью-йорку": "new_york",
}
GROUPS = {
    "headline": ("portrait.headline",),
    "essence": ("portrait.essence",),
    "biography": ("portrait.biography",),
    "appearance": ("portrait.appearance.",),
    "character": ("portrait.mind.", "portrait.personality."),
    "daily": ("portrait.daily_life.", "portrait.goals."),
}


def normalize(text):
    text = unicodedata.normalize("NFKC", text).casefold().replace("ё", "е").replace("’", "'")
    return " ".join(text.split())


def strings(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return value
    return []


def matches(value, cue):
    # Начало слова или =целое слово. В разметке нет исполняемых выражений.
    variants = normalize(cue).split("|")
    prefixes = tuple(v for v in variants if not v.startswith("="))
    exact = {v[1:] for v in variants if v.startswith("=")}
    return any(
        w in exact or w.startswith(prefixes)
        for s in strings(value) for w in re.findall(r"\w+", normalize(s))
    )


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
        # Степень родства и имя должны относиться к одной записи, не к разным людям.
        yield "detail:" + path, any(
            all(matches(line, cue) for cue in cues) for line in strings(card.get(path))
        )
    for year, cue in labels.get("years", {}).items():
        events = [line for line in card.get(TURNS, []) if matches(line, cue)]
        yield "event:" + year, bool(events) and all(YEAR.findall(line) == [year] for line in events)


def consistency(card, labels):
    age = card["age"]
    bio = card["portrait.biography"]
    if any(int(stated) != age for stated in AGE.findall(bio)):
        yield "bio:age"
    if any(START - int(year) not in {age, age + 1} for year in BORN.findall(bio)):
        yield "bio:birth"
    for city in LIVES.findall(normalize(bio)):
        if city in CITY_NAMES and CITY_NAMES[city] != card["city"]:
            yield "bio:city"
    for entry in card[TURNS]:
        if any(not START - age - 1 <= int(y) <= START for y in YEAR.findall(entry)):
            yield "history:chronology"
            break
    if not any(v > 0 for p, v in card.items() if p.startswith("languages.")):
        yield "languages:empty"
    if card["profession"] is None and card["wage"]:
        yield "wage:no_profession"
    for key, value in card.items():
        if not key.startswith("portrait."):
            continue
        for line in strings(value):
            for label, prefix, number, unit in MONEY.findall(normalize(line)):
                path = "wage" if label.startswith(("зарплат", "оклад")) else "cash"
                if path in labels.get("unclear", []):
                    yield "unclear:" + path
                if prefix or (unit and not unit.startswith(("₴", "грн", "грив", "uah"))):
                    yield "money:currency"
                elif float(number.replace(" ", "").replace(",", ".")) != card[path]:
                    yield "money:" + path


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
    for cue in labels.get("ban", []):
        for path in sorted(card):
            if path.startswith("portrait.") and matches(card[path], cue):
                errors.append("forbidden:" + path)
    if "ask" in labels:
        reply = row.get("reply", "")
        if "?" not in reply or not matches(reply, labels["ask"]):
            errors.append("clarification:question")
    errors.extend(consistency(card, labels))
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
