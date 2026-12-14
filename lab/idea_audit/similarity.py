"""Сходство двух идей на русском. Вход модели: только проблема и способ."""
import csv
import re
from pathlib import Path

PAIRS = Path(__file__).with_name("pairs.tsv")

# Только известные части шаблонов, не «всё после первой точки».
# В местном предложении сохраняем конкретную проверку и её ограничения.
INTRO = re.compile(
    r"^(?:проверить спрос на платную помощь|сравнить два варианта решения|"
    r"показать пути участников на выставке|собрать предложения жителей)\.\s+"
)
PROTOCOL = re.compile(
    r"\. (?:сравнить [^.]+ в пробной и контрольной группах|"
    r"предложить платную пробу\. сопоставить [^.]+ до и после нее и спросить о повторном заказе|"
    r"вместе с соседями проверить [^.]+ до и после запуска|"
    r"превратить опыт участников в интерактивную выставку\. "
    r"предложить зрителям угадать [^.]+ до показа данных)\."
)
CITIES = re.compile(
    r"\b(?:киев|варшав|берлин|лондон|праг|львов|лиссабон|стамбул|"
    r"нью[- ]йорк|сан[- ]франциско|тбилиси|токио)[а-я]*\b"
)
STOP = set("для чтобы там где или при что как это все про через над под между "
           "тот эту его еще лишь очень уже пока тоже сразу новый новая лучший "
           "проект идея вариант тест".split())
NEGATIVE = {"не", "нет", "без", "ни", "нельзя"}
# Короткие основы и немного общих глагольных синонимов. Не используем
# заголовки, город, направление, имена, принадлежность к каталогу или исходы.
ALIASES = (
    ("предупреж", "предупред", "уведом", "оповещ", "оповест", "сообщ"),
    ("отмет", "отмеч", "нанес", "нанос", "помет", "помеч"),
    ("каталог", "список", "списк", "перечен", "перечн"),
    ("трудно", "сложно"),
)


def stem(word):
    for number, starts in enumerate(ALIASES):
        if word.startswith(starts):
            return number
    return word[:4]


def words_of(s):
    return set(re.findall(r"\b[а-я]+\b", CITIES.sub(" ", s))) - STOP


def signature(text, method=False):
    s = " ".join(text.casefold().replace("ё", "е").split())
    # Если перемешали даже слова рамки, остаётся равенство полных мешков.
    original = frozenset(words_of(s)) if method else None
    if method:
        s = PROTOCOL.sub(" ", INTRO.sub("", s))
    words = words_of(s)
    terms = {stem(w) for w in words - NEGATIVE
             if len(w) >= 3 and re.search("[аеёиоуыэюя]", w)}
    # Номер выпуска, эмодзи или одно общее слово сами не образуют идею.
    if len(terms) < 2:
        return None
    return frozenset(words & NEGATIVE), frozenset(terms), original


def similarity(a, b):
    if not a or not b:
        return 0.0
    if a[2] and a[2] == b[2]:
        return 1.0
    if a[0] != b[0]:
        return 0.0
    return 2 * len(a[1] & b[1]) / (len(a[1]) + len(b[1]))


def read_pairs(path=PAIRS):
    parts = {"dev": [], "test": []}
    family_split = {}
    with path.open(encoding="utf-8", newline="") as f:
        for line, row in enumerate(csv.DictReader(f, delimiter="\t"), 2):
            part, family = row["split"], row["family"]
            if part != family_split.setdefault(family, part):
                raise ValueError(f"семейство {family} попало в обе выборки")
            if row["same"] not in {"0", "1"}:
                raise ValueError(f"неизвестная метка в строке {line}")
            score = min(similarity(signature(row[f"{key}_a"], method),
                                   signature(row[f"{key}_b"], method))
                        for key, method in (("need", False), ("method", True)))
            parts[part].append((line, family, row["same"] == "1", score))
    for part, pairs in parts.items():
        if len({label for _, _, label, _ in pairs}) != 2:
            raise ValueError(f"для {part} нужны оба класса")
    return parts


def evaluate(pairs, threshold):
    tp = fp = fn = 0
    errors = []
    for line, family, same, score in pairs:
        predicted = score >= threshold
        tp += predicted and same
        fp += predicted and not same
        fn += not predicted and same
        if same != predicted:
            errors.append({"line": line, "family": family, "type": "FP" if predicted else "FN",
                           "score": round(score, 6)})
    return {
        "pairs": len(pairs), "families": sorted({row[1] for row in pairs}),
        "tp": tp, "fp": fp, "fn": fn, "tn": len(pairs) - tp - fp - fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn), "f1": 2 * tp / (2 * tp + fp + fn), "errors": errors,
    }


def tune(dev):
    """Максимум F1 на dev, при равенстве выбираем более строгий порог."""
    candidates = {s for _, _, _, s in dev if s > 0} | {1.0}
    return max(candidates, key=lambda t: (evaluate(dev, t)["f1"], t))
