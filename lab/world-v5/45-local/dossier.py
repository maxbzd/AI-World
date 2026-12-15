"""Build one typed Founder. Model output never supplies a number or a reference."""
from __future__ import annotations
from copy import deepcopy
import hashlib
import json
import random
import re

from facts import edit, parse
from sketches import MEMORIES, CHOICES
from studio import compact, HERE

RULES = json.loads((HERE / "rules.json").read_text(encoding="utf8"))
PATHS = {
    "name": "name", "age": "age", "city": "city", "sex": "sex", "district": "district",
    "profession": "profession", "field": "occupation.field", "schedule": "occupation.schedule",
    "wage": "wage", "cash": "cash", "height": "portrait.appearance.height_cm",
    "hobby": "portrait.daily_life.hobbies", "goal": "portrait.goals.long_term",
    "constraint": "portrait.personality.values", "nature": "portrait.personality.temperament",
}


def digest(obj):
    return hashlib.sha256(compact(obj).encode()).hexdigest()


def leaves(d, prefix=""):
    result = {}
    for k,v in d.items():
        path = prefix + k
        if isinstance(v, dict):
            result.update(leaves(v, path + "."))
        else:
            result[path] = v
    return result


def diff(one, two):
    a, b = leaves(one), leaves(two)
    return [(k, a.get(k), b.get(k)) for k in sorted(a.keys() | b.keys())
            if k not in a or k not in b or compact(a[k]) != compact(b[k])]


def plan(text):
    f = parse(text)
    city = f.get("city","kyiv")
    if f.get("district","podilskyi") not in RULES["cities"][city]:
        raise ValueError("Район не относится к городу R6")
    if f.get("field", "operations") not in RULES["fields"]:
        raise ValueError("Уточните направление из rules.json")
    for key in ("goal", "hobby", "constraint", "nature", "profession"):
        if key not in f:
            continue
        value = f[key]
        if (not re.search("[А-Яа-яЁёІіЇїЄє]{2}",value) or
                re.search(r"[0-9<>|;:$€₴]|\b(?:младенец|ребёнок|подросток|лет|зарплата|оклад|гривен)\b",value,re.I)):
            raise ValueError("Проверьте даты, суммы и факты отдельно: " + key)
    if len(f["goal"].split()) < 2 or len(f["name"]) > 120:
        raise ValueError("Уточните имя и конкретную цель")
    aim = f["goal"].casefold()
    if re.search(r"\bне хочет\b.+\b(?:но|и)\s+хочет\b",aim):
        raise ValueError("Уточните противоречивое желание")
    ban = f.get("constraint","").casefold()
    if ((re.search("не работа|без работ",ban) and f["profession"].lower() != "нет") or
        (re.search("без оклада|не получа",ban) and f.get("wage",0)) or
        ("без смен" in ban and f.get("schedule") == "shifts") or
        ("без заказ" in ban and f.get("schedule") == "freelance")):
        raise ValueError("Ограничение противоречит занятости")
    return f


def work_detail(card):
    """One grounded practice; avoid inventing a boss, institution or income."""
    if not card["profession"]:
        return "Сейчас без оплачиваемой работы; время на личные планы распределяет самостоятельно."
    job = card["occupation"]
    heading = {"full_time":"Полный день","part_time":"Неполный день",
               "shifts":"Смены","freelance":"Разовые заказы без оклада"}[job["schedule"]]
    groups = [
        ("engineering mechanics repair electronics construction","перед началом проверяет, чем заменить самую хрупкую деталь"),
        ("music singing acting dance speaking","перед выступлением прислушивается к тишине в дальнем углу комнаты"),
        ("writing reading editing language story journalism","читает трудное место вслух, чтобы услышать двусмысленность"),
        ("craft sewing design drawing architecture","сохраняет пробный образец рядом с исправленным вариантом"),
        ("planning logistics transport navigation driving","ищет запасной маршрут на случай задержки"),
        ("statistics accounting audit finance data","возвращается к исходным записям, если итог выглядит слишком гладко"),
        ("teaching mentoring care listening service","просит собеседника своими словами повторить договорённость"),
        ("photo video","сравнивает две версии при разном освещении"),
        ("gardening agriculture","записывает изменения до полива и после него"),
        ("coding automation testing","начинает с маленького примера и меняет всего одну деталь за раз"),
    ]
    practice = next((line for keys,line in groups if job["field"] in keys.split()),
                    "оставляет короткую заметку, с чего продолжить завтра")
    return f"{heading}: {practice}."


def assemble(f, picks, seed, prose=None):
    if set(picks) != {"memory","choice"} or not all(type(x) is int and 0 <= x < 12 for x in picks.values()):
        raise ValueError("Не хватает двух подтверждённых сцен")
    if prose is not None and set(prose) != set(picks):
        raise ValueError("Не заполняю пропуск в свободной генерации")
    rng = random.Random(str(seed) + digest(f))
    pick = rng.choice
    motive, voice, childhood, headline, flaw, habit, talent = MEMORIES[picks["memory"]]
    decision, scene, step, change = CHOICES[picks["choice"]]
    if prose is not None:
        childhood, scene = prose["memory"], prose["choice"]
    role = None if f["profession"].casefold()=="нет" else f["profession"]
    career = "Сейчас без оплачиваемой работы." if role is None else "Нынешнее занятие: " + role + "."
    intent = f["goal"]
    trait = f.get("nature", pick(["осторожность в споре", "любопытство к мелочам",
                                  "упрямство при выборе", "доверие к знакомым"]))
    rhythm = rng.randint(28,79)
    if re.search("тих|замкнут|интроверт",trait,re.I):
        rhythm = rng.randint(16,31)
    elif re.search("общител|экстраверт",trait,re.I):
        rhythm = rng.randint(70,92)
    summary = f"В основе решений — {motive}. Слабое место: {flaw}."
    bio = pick([
        f"{career} Есть личное дело: {intent}. {scene}",
        f"Ближайший замысел — {intent}. {scene} {career}",
        f"{scene} Причина проста: хочется {intent}. {career}",
    ])
    if len(bio) < 120:
        bio += " Для этого нужно " + step + "."
    appearance = rng.randint(34,83)
    portrait = {
        "headline":headline, "essence":voice, "biography":bio,
        "appearance":dict(attractiveness=appearance, height_cm=f.get("height",rng.randint(154,191)),
            build=pick(["крепкие плечи","подвижная худощавая фигура","короткий уверенный шаг"]),
            distinguishing=pick(["веснушки на переносице","ямочка на левой щеке","приподнятая бровь"]),
            face=pick(["округлое","узкое","скуластое"]), eyes=pick(["серые","карие","зелёные"]),
            hair=pick(["каштановые","тёмные","русые"]), skin=pick(["светлая","смуглая","оливковая"]),
            style=pick(["Потёртая куртка с крупными пуговицами","Однотонная рубашка с узкими манжетами",
                        "Плотный жакет с накладными карманами","Мягкий шарф в мелкую клетку"]),
            voice=pick(["негромкий, с хрипотцой","звонкий, с мягким акцентом","низкий, чуть глуховатый"])),
        "mind":dict(intelligence=rng.randint(39,82),talents=[talent],education="Общее образование",
            learning_style=pick(["через наблюдение","на слух","короткими пробами"]),
            way_of_thinking=pick(["Сопоставляет последствия двух решений","Ищет знакомую деталь в новой задаче",
                                  "Вначале ищет исключение из правила"])),
        "personality":dict(summary=summary, temperament=trait,
            values=[f["constraint"]] if "constraint" in f else [motive], fears=["обесценить чужие старания"],
            dreams=["найти время на главное"], flaws=[flaw], quirks=[pick(["считает ступеньки","щёлкает ручкой","мурлычет без слов"])],
            humor=pick(["сухая ирония","игра слов","нелепые сравнения"]),
            speech_style=pick(["переспрашивает про детали","делает паузу перед ответом","любит короткие фразы"])),
        "history":dict(childhood=childhood, family=pick(["Дома часто спорили о мелочах",
            "Семейные новости узнавали за чаем","В семье привыкли оставлять записки"]),
            education_path="После школы продолжает учиться на практике", turning_points=[change]),
        "daily_life":dict(home=pick(["Снимает комнату с окном во двор","У входа в съёмную квартиру тесно от обуви",
            "Снимает квартиру с низкими потолками","У окна в съёмной комнате стоит узкий стол"]),
            habits=[habit], hobbies=[f.get("hobby",pick(["пешие прогулки","бумажные фигурки","слушать записи улиц","настольные игры"]))],
            tastes=pick(["тёмный хлеб с мёдом","морс с мятой","холодный чай с лимоном","яблоки с корицей"]),
            wardrobe=pick(["вязаная шапка","старый дождевик","джинсовая рубашка"])),
        "relationships":dict(family_members=[], friends=pick(["Остались друзья со школы",
            "По праздникам пишет старой компании","Иногда зовёт соседа на чай"]),
            love_life="Не обсуждает личную жизнь с малознакомыми"),
        "secrets":[], "goals":dict(short_term=[step],long_term=[intent]),
    }
    def trait_score(x):
        # Exact binary fractions survive the f32 round-trip in R6.
        return round(x*32/100)/32
    card = dict(real=False, name=f["name"], age=f["age"], sex=f["sex"], profession=role,
                city=f.get("city","kyiv"), district=f.get("district","podilskyi"),
                wage=f.get("wage",0), cash=f.get("cash",3500), citizenship="UA", owns_home=False,
                languages={"ru":.875,"uk":.75}, lifestyle="standard", skill=rng.randint(32,74),
                traits=dict(openness=trait_score(rng.randint(25,83)),conscientiousness=trait_score(rng.randint(32,89)),
                            extraversion=trait_score(rhythm),agreeableness=trait_score(rng.randint(29,85)),neuroticism=trait_score(rng.randint(19,81))),
                body=dict(appearance=appearance, health=rng.randint(65,96), mood=rng.randint(45,79),
                          energy=rng.randint(47,86),fitness=rng.randint(33,80)),portrait=portrait)
    if role:
        card["occupation"] = {"field": f.get("field","operations"),"schedule": f.get("schedule","full_time")}
    portrait["history"]["career"] = work_detail(card)
    if "constraint" in f and len(f["constraint"]) > 0:
        portrait["essence"] += " Моя граница: " + f["constraint"] + "."
    if len(bio) < 120 or childhood.casefold()==scene.casefold():
        raise ValueError("Слишком короткая биография или повтор эпизода")
    return card


def wire(card):
    """Creation envelope without server-owned fields; for the real R6 control."""
    p = deepcopy(card)
    p.pop("real")
    p["body"].pop("appearance")
    return compact({"reply":"Проверьте все предложенные детали перед записью.", "person":p})


def supporting(seed):
    """For arm B only. Never stand in for an absent generated scene."""
    return {"memory":(seed//100)%12,"choice":(seed//100+5)%12}


def trace(f, card, picks, changes=(), free=False):
    flat = leaves(card)
    result = dict.fromkeys(flat,"предложение кода, проверить")
    for k in f:
        result[PATHS[k]] = "из описания"
    for path in ("portrait.headline","portrait.personality.summary","portrait.personality.flaws",
                 "portrait.history.childhood","portrait.daily_life.habits","portrait.mind.talents",
                 "portrait.essence"):
        result[path] = f"выбор модели M{picks['memory']+1}, авторский текст" + (
            " + ограничение из описания" if path=="portrait.essence" and "constraint" in f else "")
    for path in ("portrait.goals.short_term","portrait.history.turning_points","portrait.biography"):
        result[path] = f"выбор модели D{picks['choice']+1}, авторский текст" + (
            " + работа и цель из описания" if path=="portrait.biography" else "")
    result["portrait.history.career"] = "предложение по занятости, графику и направлению R6"
    if "constraint" not in f:
        result["portrait.personality.values"] = f"выбор модели M{picks['memory']+1}, авторский текст"
    if "nature" in f:
        result["traits.extraversion"] = "предложение кода с учётом характера"
    result["body.appearance"] = "из portrait.appearance.attractiveness"
    result["real"] = "системное: только вымышленные"
    if free:
        result = {k:(v.replace("выбор модели", "фиксированный модуль кода")
                     if v.startswith("выбор модели") else v) for k,v in result.items()}
        result["portrait.history.childhood"] = "свободный текст локальной модели"
        result["portrait.biography"] = "поступок от модели + работа и цель из описания"
    for path, _, _ in changes:
        result[path] = "явная правка"
    if set(result) != set(flat):
        raise ValueError("Неполная карта происхождения")
    empty = [k for k,v in flat.items() if v is None or v == [] or v == ""]
    return result, empty


def revise(card, request, locks, f):
    other, delta = edit(card,request,locks)
    if diff(card,other) != [delta]:
        raise ValueError("Скрытые изменения: правка отменена")
    if delta[0]=="wage" and delta[2] and re.search("без оклада|не получа",f.get("constraint",""),re.I):
        raise ValueError("Оклад противоречит ограничению")
    return other,delta
