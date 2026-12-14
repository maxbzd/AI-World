"""Осторожные проверки конкретных формулировок RU/UK, не анализ смысла прозы."""

import re
import unicodedata
from decimal import Decimal


def normalize(text):
    text = unicodedata.normalize("NFKC", text).casefold().replace("ё", "е").replace("’", "'").replace("ʼ", "'")
    return " ".join(text.split())


def strings(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return value
    return []


def words(text):
    return re.findall(r"[^\W_]+(?:'[^\W_]+)*", normalize(text))


NEGATIVE = {"не", "ні", "нет", "немає", "без", "жодного", "жодної", "неправда"}
ADDITIVE = {"только", "лишь", "лише", "тільки"}
DENIED_EVENT = re.compile(
    r"^\s*(?:(?:так и|так і)\s+)?не\s+(?:состоял|відбув|сталося|случил|произош|стався|сталась)"
)


def matches(text, cue, *, affirmative=False):
    """Начало слова или =целое слово; отрицания проверяются в коротком контексте."""
    variants = normalize(cue).split("|")
    prefixes = tuple(v for v in variants if not v.startswith("="))
    exact = {v[1:] for v in variants if v.startswith("=")}
    for line in strings(text):
        fragments = re.split(r"[.,;!?]", normalize(line)) if affirmative else [line]
        for fragment in fragments:
            tokens = words(fragment)
            for i, token in enumerate(tokens):
                if token not in exact and not token.startswith(prefixes):
                    continue
                if affirmative:
                    # «Не её брат», но не «не только брат». Без догадки о длинной области отрицания.
                    if any(tokens[j] in NEGATIVE and tokens[j + 1] not in ADDITIVE
                           for j in range(max(0, i - 2), i)):
                        continue
                    if DENIED_EVENT.match(" ".join(tokens[i + 1:])):
                        continue
                return True
    return False


def question_about(reply, cue):
    # Тема и вопрос в одном предложении, не «Понимаешь? Я выбрал зарплату.».
    sentences = re.split(r"[!;\n]|\.(?!\d)", reply)
    return any(matches(q, cue) for s in sentences for q in re.findall(r"[^?]+\?", s))


AGE = re.compile(
    r"(?:(?:ей|ему|їй|йому|мне|мені|мне сейчас|мені зараз|ей сейчас|їй зараз|"
    r"ему сейчас|йому зараз|возраст|вік)\s*:?\s*|:\s*)?"
    r"(\d{1,3})\s*(?:лет|год|года|роки|років|рік)(?!\w)(?=\s*(?:[,;.!?»]|$))"
)
BORN = re.compile(r"(?:родился|родилась|народився|народилася|народилась)\s+(?:в|у)\s*(\d{4})\b")
LIVES = re.compile(r"(?:живет|живу|живешь|живете|живе|живеш|живемо|мешкає|мешкаю|"
                   r"проживает|проживає)\s+(?:в|у|во)\s+([\w-]+)")
CITY_NAMES = {
    "киеве": "kyiv", "києві": "kyiv", "львове": "lviv", "львові": "lviv",
    "одессе": "odesa", "одесі": "odesa", "варшаве": "warsaw", "варшаві": "warsaw",
    "праге": "prague", "празі": "prague", "берлине": "berlin", "берліні": "berlin",
    "лондоне": "london", "лондоні": "london", "стамбуле": "istanbul", "стамбулі": "istanbul",
    "тбилиси": "tbilisi", "тбілісі": "tbilisi", "токио": "tokyo", "токіо": "tokyo",
    "нью-йорке": "new_york", "нью-йорку": "new_york",
}
NOW = r"(?:сейчас|теперь|зараз|тепер|нині|ныне|станом на 2019 рік)"
START = 2019


def profile_issues(text, card):
    """Только начала фраз о самом человеке: не приписываем героям возраст и город близких."""
    name = normalize(card["name"])
    subjects = "|".join(map(re.escape, (name, name.split()[0]))) + r"|она|он|вона|він|я|вы|ти|ви"
    subject = re.compile(rf"(?:{subjects})(?:,\s*|\s+)")
    now = re.compile(NOW + r"\s+")
    for line in re.split(r"[.!?;]\s*|[\r\n]+", text):
        line = normalize(line).lstrip("«\"")
        line = now.sub("", line, count=1)
        line = now.sub("", subject.sub("", line, count=1), count=1)
        m = AGE.match(line)
        if m and int(m[1]) != card["age"]:
            yield "age"
        m = BORN.match(line)
        if m and START - int(m[1]) not in {card["age"], card["age"] + 1}:
            yield "birth"
        m = LIVES.match(line)
        if m and m[1] in CITY_NAMES and CITY_NAMES[m[1]] != card["city"]:
            yield "city"


# Сумма после явной финансовой метки. Символы и код могут предшествовать числу.
WAGES = r"зарплат\w*|оклад\w*"
FINANCE = WAGES + r"|накоплен\w*|сбережен\w*|заощаджен\w*|готівк\w*|на руках"
UAH = r"(?:₴|(?:грн|грив\w*|uah)\b)"
FOREIGN = (
    r"(?:[$€£₺₽¥₪₹₾฿₩₦₱₫₸]|(?:usd|eur|pln|czk|gbp|cad|try|aed|gel|ils|sek|egp|thb|"
    r"jpy|rub|byn|cny|inr|ngn|brl|chf|huf|ron|krw|nok|dkk|aud|nzd|евро|євро|злот\w*|"
    r"дол[л]?ар\w*|крон\w*|фунт\w*|лир\w*|лір\w*|лар[иі]|иен\w*|єн\w*|рубл\w*|"
    r"рупи\w*|рупі\w*|юан\w*|шекел\w*)\b)"
)
UNIT = rf"(?:{UAH}|{FOREIGN})"
NUMBER = r"[+\-−]?(?:\d{1,3}(?:[ .,']\d{3})+|\d+)(?:[.,]\d{1,2})?(?!\d|[.,]\d)"
MONEY = re.compile(
    rf"(?:^|[;!?]|\.\s+|,\s+)\s*(?:{NOW}\s+)?\b(?P<label>{FINANCE})"
    rf"\s*(?P<exact>[:=—–])?\s*(?P<pre>{UNIT})?\s*(?P<num>{NUMBER})\s*(?P<post>{UNIT})?"
)
OTHER_PERIOD = re.compile(
    r"^\s*(?:(?:в|у|за|на|за один)\s+(?:рік|рок|год|тиждень|неделю|день|добу)\b|"
    r"ежегодно|щорічно|щороку|щотижня|еженедельно)"
)


def money_issues(text, card, unclear):
    text = normalize(text)
    for m in MONEY.finditer(text):
        units = [m[k] for k in ("pre", "post") if m[k]]
        if not units and not m["exact"]:
            continue  # Без валюты или явного присваивания это может быть не сумма.
        path = "wage" if re.fullmatch(WAGES, m["label"]) else "cash"
        if path in unclear:
            yield "unclear:" + path
        if any(not re.fullmatch(UAH, unit) for unit in units):
            yield "money:currency"
        else:
            number = m["num"].replace("−", "-")
            parts = re.split(r"([.,]\d{1,2})$", number, maxsplit=1)
            canonical = re.sub(r"[ .,'’]", "", parts[0])
            if len(parts) > 1:
                canonical += "." + parts[1][1:]
            if Decimal(canonical) != Decimal(str(card[path])):
                yield "money:" + path
        if path == "wage" and OTHER_PERIOD.match(text[m.end():]):
            yield "money:period"
