"""Сходство двух идей на русском. Вход модели: только проблема и способ."""
import csv
import re
from pathlib import Path
from typing import NamedTuple

PAIRS = Path(__file__).with_name("pairs.tsv")
BLIND = Path(__file__).with_name("blind.tsv")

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
TIMING = {"до": "before", "перед": "before", "после": "after"}
MOVEMENT = ("перенос", "перенест", "перевоз", "перевез", "переда",
            "достав", "перемещ", "перемест", "отправл", "отправи")
WORD = re.compile(r"\b[а-я]+\b")
# Короткая область действия: не переносим маркер на следующую часть фразы.
PART = re.compile(r"[.!?,;:]+|\b(?:и|или|но|а)\b")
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


def informative(w):
    return len(w) >= 3 and w not in STOP and w not in NEGATIVE and re.search("[аеёиоуыэюя]", w)


def words_of(s):
    return set(WORD.findall(CITIES.sub(" ", s))) - STOP


def scope(s):
    """Якоря отрицания и времени; не полноценный синтаксический разбор."""
    negated, before, after = set(), set(), set()
    when = {"before": before, "after": after}
    for part in PART.split(s):
        words = WORD.findall(part)
        for i, word in enumerate(words[:-1]):
            # Два ближайших слова покрывают «без письменного согласия» и
            # «после завершения работ», не отменяя всю карточку из-за «без».
            near = {stem(w) for w in words[i + 1:i + 3] if informative(w)}
            if word in NEGATIVE:
                negated.update(near)
            elif word in TIMING:
                when[TIMING[word]].update(near)
    return frozenset(negated), frozenset(before), frozenset(after)


def route(s):
    if not any(word.startswith(MOVEMENT) for word in WORD.findall(s)):
        return None
    # Только явная пара «из/от X → в/на/к Y», независимо от места в предложении.
    source = {stem(w) for w in re.findall(r"\b(?:из|от) ([а-я]+)\b", s) if informative(w)}
    target = {stem(w) for w in re.findall(r"\b(?:в|на|к) ([а-я]+)\b", s) if informative(w)}
    if len(source) == len(target) == 1 and source != target:
        return next(iter(source)), next(iter(target))
    return None


class Signature(NamedTuple):
    negated: frozenset
    terms: frozenset
    original: frozenset
    before: frozenset
    after: frozenset
    route: tuple | None
    exclusion: bool

    def intervention_key(self):
        return self.negated, self.terms, self.before, self.after, self.route, self.exclusion


def signature(text, method=False):
    s = " ".join(text.casefold().replace("ё", "е").split())
    # Если перемешали даже слова рамки, остаётся равенство полных мешков.
    original = frozenset(words_of(s))
    if method:
        s = PROTOCOL.sub(" ", INTRO.sub("", s))
    terms = frozenset(stem(w) for w in words_of(s) if informative(w))
    # Номер выпуска, эмодзи или одно общее слово сами не образуют идею.
    if len(terms) < 2:
        return None
    negated, before, after = scope(CITIES.sub(" ", s))
    return Signature(negated, terms, original, before, after, route(s) if method else None,
                     method and "без" in words_of(s))


def similarity(a, b):
    if not a or not b:
        return 0.0
    if ((a.before - a.after) & (b.after - b.before)
            or (a.after - a.before) & (b.before - b.after)):
        return 0.0
    if a.route and b.route and a.route == b.route[::-1]:
        return 0.0
    if (a.negated & (b.terms - b.negated) or b.negated & (a.terms - a.negated)):
        return 0.0
    if a.original == b.original:
        return 1.0
    # В способе «без X» явно ограничивает вмешательство. При другой
    # явной форме отрицания оставляем решение проверке области действия.
    if a.exclusion != b.exclusion:
        no_exclusion = b if a.exclusion else a
        if not no_exclusion.original & NEGATIVE:
            return 0.0
    return 2 * len(a.terms & b.terms) / (len(a.terms) + len(b.terms))


def read_pairs(path=PAIRS, *, splits=("dev", "test")):
    parts = {k: [] for k in splits}
    family_split = {}
    with path.open(encoding="utf-8", newline="") as f:
        for line, row in enumerate(csv.DictReader(f, delimiter="\t"), 2):
            part, family = row.get("split", "blind"), row["family"]
            if part not in parts:
                raise ValueError(f"неизвестная выборка в строке {line}: {part}")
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


def validation():
    parts = read_pairs()
    threshold = tune(parts["dev"])
    blind = read_pairs(BLIND, splits=("blind",))["blind"]
    if {r[1] for r in blind} & {r[1] for group in parts.values() for r in group}:
        raise ValueError("семейство слепой проверки попало в исходную разметку")
    return threshold, {"threshold": threshold,
                       **{k: evaluate(v, threshold) for k, v in parts.items()},
                       "blind": evaluate(blind, threshold)}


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
