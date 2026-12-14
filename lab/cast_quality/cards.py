"""Полный Founder и точечные изменения редактора. Никакого исправления ответов на глаз."""

import copy
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORLD = ROOT / "data" / "world"
PACK = WORLD / "kyiv-2019"
MIRROR = "body.appearance"
PROTECTED = {"id", "real", "portrait.memories"}
TURNS = "portrait.history.turning_points"


def catalogs():
    """Те же исходные таблицы, что у Sim::studio_districts и prepare_cast."""
    world = tomllib.loads((PACK / "world.toml").read_text(encoding="utf-8"))
    migration = tomllib.loads((WORLD / "migration.toml").read_text(encoding="utf-8"))
    jobs = tomllib.loads((PACK / "professions.toml").read_text(encoding="utf-8"))
    home = [d["id"] for d in world["district"]]
    districts = {c["id"]: c.get("districts") or home for c in migration["city"]}
    districts[world.get("home_city", "kyiv")] = home
    return (
        districts,
        {c["id"] for c in migration["country"]},
        {lang for c in migration["country"] for lang in c["languages"]},
        {p["id"] for p in jobs["profession"]},
    )


CITIES, COUNTRIES, LANGUAGES, JOBS = catalogs()


def blank():
    """Детерминированный аналог blank() с заранее добавленными языковыми ползунками."""
    return {
        "id": 1, "name": "Новый персонаж", "sex": "male", "age": 25,
        "city": "kyiv", "district": "pecherskyi", "profession": None,
        "wage": 0, "cash": 5000, "owns_home": False, "lifestyle": "standard",
        "citizenship": "UA", "languages": dict.fromkeys(sorted(LANGUAGES), 0) | {"uk": 1},
        "skill": 50, "real": False,
        "traits": {
            "openness": 0.5, "conscientiousness": 0.5, "extraversion": 0.5,
            "agreeableness": 0.5, "neuroticism": 0.5,
        },
        "body": {"health": 95, "mood": 60, "energy": 80, "appearance": 50, "fitness": 50},
        "portrait": {
            "headline": "", "essence": "", "biography": "", "secrets": [],
            "appearance": {
                "height_cm": 170, "build": "", "hair": "", "eyes": "", "skin": "",
                "face": "", "style": "", "voice": "", "distinguishing": "",
                "attractiveness": 50,
            },
            "mind": {
                "intelligence": 50, "talents": [], "education": "",
                "learning_style": "", "way_of_thinking": "",
            },
            "personality": {
                "summary": "", "temperament": "", "values": [], "fears": [],
                "dreams": [], "flaws": [], "quirks": [], "humor": "", "speech_style": "",
            },
            "history": {
                "childhood": "", "family": "", "education_path": "",
                "career": "", "turning_points": [],
            },
            "daily_life": {
                "home": "", "habits": [], "hobbies": [], "tastes": "", "wardrobe": "",
            },
            "relationships": {"love_life": "", "friends": "", "family_members": []},
            "goals": {"short_term": [], "long_term": []},
        },
    }


def leaves(obj, prefix=""):
    """Только для доверенного образца либо уже проверенной карточки."""
    out = {}
    for key, value in obj.items():
        path = prefix + key
        if isinstance(value, dict):
            out.update(leaves(value, path + "."))
        else:
            out[path] = value
    return out


def put(card, path, value):
    *steps, key = path.split(".")
    obj = card
    for step in steps:
        obj = obj[step]
    obj[key] = copy.deepcopy(value)


class Invalid(ValueError):
    """Брак ответа на один ID. Ошибка состава всей выгрузки обрабатывается выше."""


def validate_leaf(path, value, example):
    if path == "profession":
        if value is not None and (not isinstance(value, str) or value not in JOBS):
            raise Invalid("profession:unknown")
    elif isinstance(example, bool):
        if type(value) is not bool:
            raise Invalid("type:" + path)
    elif isinstance(example, str):
        if not isinstance(value, str):
            raise Invalid("type:" + path)
    elif isinstance(example, list):
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise Invalid("type:" + path)
    else:
        low, high = 0, 100
        if path == "id":
            low, high = 1, 9_999_999
        elif path == "age":
            low, high = 18, 120  # У лаборатории только взрослые.
        elif path in ("cash", "wage"):
            high = 10**10
        elif path.startswith(("traits.", "languages.")):
            high = 1
        elif path == "portrait.appearance.height_cm":
            high = 300
        if type(value) not in (int, float) or (path in {"age", "id"} and type(value) is not int):
            raise Invalid("type:" + path)
        if not low <= value <= high:
            raise Invalid("range:" + path)


def validate_tree(obj, sample, prefix=""):
    # Не разворачивать недоверенный JSON в плоские пути до проверки формы:
    # {"portrait": {"history.career": ...}} не эквивалентен вложенной карточке.
    if not isinstance(obj, dict):
        raise Invalid("object:" + prefix.rstrip("."))
    if prefix == "languages.":
        for key, value in obj.items():
            if key not in LANGUAGES:
                raise Invalid("language:unknown")
            validate_leaf(prefix + key, value, 0)
        return
    for key in sorted(set(obj) - set(sample)):
        if prefix == "portrait." and key == "memories":
            validate_leaf(prefix + key, obj[key], [])
        else:
            raise Invalid("extra:" + prefix + key)
    for key, example in sample.items():
        if key not in obj:
            raise Invalid("missing:" + prefix + key)
        if isinstance(example, dict):
            validate_tree(obj[key], example, prefix + key + ".")
        else:
            validate_leaf(prefix + key, obj[key], example)


def validate(card):
    validate_tree(card, blank())
    if not card["name"].strip() or len(card["name"]) > 120:
        raise Invalid("name:invalid")
    if card["sex"] not in {"female", "male"}:
        raise Invalid("sex:unknown")
    if card["lifestyle"] not in {"budget", "standard", "premium"}:
        raise Invalid("lifestyle:unknown")
    if card["citizenship"] not in COUNTRIES:
        raise Invalid("citizenship:unknown")
    if card["district"] not in CITIES.get(card["city"], ()):
        raise Invalid("city:district")
    if card["body"]["appearance"] != card["portrait"]["appearance"]["attractiveness"]:
        raise Invalid("body:mirror")


def materialize(before, row, locked=()):
    """Или полный снимок, или один ответ студии. Исходную карточку не меняем."""
    if not isinstance(row.get("reply", ""), str):
        raise Invalid("type:reply")
    if set(row) - {"id", "artificial", "card", "reply", "changes"}:
        raise Invalid("extra:envelope")
    if "artificial" in row and type(row["artificial"]) is not bool:
        raise Invalid("type:artificial")
    if "card" in row and "changes" not in row:
        card = copy.deepcopy(row["card"])
    elif "changes" in row and "card" not in row and "reply" in row:
        card = copy.deepcopy(before)
        if not isinstance(row["changes"], dict):
            raise Invalid("type:changes")
        edits = dict(row["changes"])
        # Включая случай, когда город совпадает с исходным: studio.js:validate.
        city = edits.get("city")
        if isinstance(city, str) and city in CITIES and "district" not in edits:
            edits["district"] = CITIES[city][0]
        allowed = leaves(before).keys() - {"id", MIRROR, "portrait.memories"}
        for path, value in edits.items():
            if path not in allowed:
                raise Invalid("path:" + path)
            if path in locked:
                raise Invalid("locked:" + path)
            put(card, path, value)
        card["body"]["appearance"] = card["portrait"]["appearance"]["attractiveness"]
    else:
        raise Invalid("envelope:expected_card_or_reply_changes")
    validate(card)
    # Пустые memories отсутствуют в сериализации Portrait.
    if not card["portrait"].get("memories"):
        card["portrait"].pop("memories", None)
    return card
