"""Семья объединяет ввод с клавиатуры, расшифровку и правки готового досье."""

import json
from dataclasses import dataclass

from .cards import CITIES, HERE, PROTECTED, TURNS, blank, leaves, put, validate


@dataclass
class Case:
    id: str
    split: str
    lang: str
    family: str
    mode: str
    channel: str
    message: str
    before: dict
    labels: dict

    @property
    def locked(self):
        return PROTECTED.union(self.labels.get("locked", []))

    @property
    def required(self):
        keys = set(self.labels.get("equal", {}))
        keys.update(self.labels.get("max", {}))
        keys.update(self.labels.get("contains", {}))
        if self.labels.get("years"):
            keys.add(TURNS)
        return keys

    @property
    def creative(self):
        if self.mode == "edit":
            return set()
        return (leaves(self.before).keys() - self.required - self.locked
                - set(self.labels.get("unclear", [])) - {"body.appearance"})

    def prompt(self):
        """В выгрузке нет ключа ответов, регулярных выражений или исправлений."""
        return {
            "id": self.id, "lang": self.lang, "mode": self.mode, "channel": self.channel,
            "date": "2019-01-01", "person": self.before, "message": self.message,
            "locks": sorted(self.locked.intersection(leaves(self.before))),
        }


# Одно общее условие задачи. Не требуем галлюцинаций там, где просили не дополнять.
CREATE = {
    "ru": (
        "Создай полное досье вымышленного взрослого. Добавь заголовок, внутренний голос, "
        "биографию и конкретные детали внешности, характера и быта. Свободные детали придумай, "
        "неясное оставь как есть. Без профессии из списка оклад 0. Деньги в гривнах. "
    ),
    "uk": (
        "Створи повне досьє вигаданої дорослої людини. Додай заголовок, внутрішній голос, "
        "біографію та конкретні деталі зовнішності, характеру й побуту. Вільні деталі вигадай, "
        "неясне залиш без змін. Без професії зі списку оклад 0. Гроші у гривнях. "
    ),
}


def edit_seed(family):
    """Непустые значения позволяют заметить случайное затирание полей при правке."""
    person = blank()
    for path, value in family["equal"].items():
        put(person, path, value)
    if "district" not in family["equal"]:
        person["district"] = CITIES[person["city"]][0]
    person.update(family.get("max", {}))
    p = person["portrait"]
    p["headline"] = "Человек с записной книжкой"
    p["essence"] = "I write down the sound of every place I visit."
    p["biography"] = "С детства записывает в тетрадь звуки улиц. По воскресеньям перечитывает свои записи."
    p["daily_life"]["hobbies"] = ["зарисовки", "походы"]
    p["goals"]["short_term"] = ["найти удобную ручку"]
    p["appearance"]["style"] = "Вельветовая куртка с карманами"
    p["personality"]["values"] = ["самостоятельность"]
    p["relationships"]["friends"] = "Раз в месяц встречается с друзьями по переписке."
    return person


def cases(split="all"):
    result = {}
    seen = set()
    families = json.loads((HERE / "families.json").read_text(encoding="utf-8"))
    for family in families:
        key = family["id"]
        if key in seen or family["split"] not in {"dev", "control"}:
            raise ValueError(f"Семейство повторено или неверно размечено: {key}")
        seen.add(key)
        if split != "all" and family["split"] != split:
            continue
        for channel in ("text", "voice"):
            item = Case(
                f"{key}.{channel}", family["split"], family["lang"], key, "create", channel,
                CREATE[family["lang"]] + family[channel], blank(), family,
            )
            result[item.id] = item
        for n, edit in enumerate(family["edits"], start=1):
            item = Case(
                f"{key}.edit{n}", family["split"], family["lang"], key, "edit",
                edit.get("channel", "text"), edit["input"], edit_seed(family), edit,
            )
            result[item.id] = item
    for case in result.values():
        validate(case.before)
        labels = case.labels
        unclear = set(labels.get("unclear", ()))
        available = leaves(case.before).keys() | {"portrait.memories"}
        if ((case.required | unclear | case.locked) - available
                or case.required & (unclear | case.locked) or unclear & case.locked):
            raise ValueError(f"Несовместимая разметка: {case.id}")
    return result
