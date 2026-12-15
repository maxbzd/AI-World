"""Bounded Russian forms; unsupported facts become an explicit question."""
from __future__ import annotations
import re
from decimal import Decimal
from copy import deepcopy
from unicodedata import category

LABELS = {"имя":"name", "пол":"sex", "возраст":"age", "город":"city", "район":"district",
          "профессия":"profession", "работа":"profession", "направление":"field", "график":"schedule",
          "оклад":"wage","наличные":"cash","цель":"goal","ограничение":"constraint",
          "хобби":"hobby","рост":"height","характер":"nature"}
SCHEDULE = {"смены":"shifts","полный день":"full_time","неполный день":"part_time","по заказам":"freelance"}
SEX = {"мужской":"male","женский":"female"}
CITIES = {"киев":"kyiv","львов":"lviv","одесса":"odesa","варшава":"warsaw","прага":"prague","берлин":"berlin"}
BOUNDS = {"age":(18,120), "height":(40,272),"cash":(0,10**10),"wage":(0,10**10),
          "energy":(0,100),"mood":(0,100),"health":(0,100),"skill":(0,100)}
NAMES = r"[А-ЯЁІЇЄ][а-яёіїє’'-]+(?:\s+[А-ЯЁІЇЄ][а-яёіїє’'-]+){0,3}"


def number(value, key):
    if re.search(r'(?i)евро|доллар|рубл|USD|RUB|EUR|[$€£]',value):
        raise ValueError("Суммы только в гривнах, не конвертирую валюты")
    value = re.sub(r"\s+"," ",value.strip())
    unit = {"age":"лет|года|год","height":"см","cash":"грн|гривны|гривен|₴","wage":"грн|гривны|гривен|₴"}.get(key,"%")
    raw = r"(?:[0-9]{1,3}(?: [0-9]{3})+|[0-9]+)" + (r"(?:[.,][0-9]{1,2})?" if key in ("cash","wage") else "")
    n = rf"({raw})\s*(?:{unit})?"
    m = re.fullmatch(n + rf"(?:\s*,\s*(?:нет|точнее|поправка)\s*,?\s*{n})?",value,re.I)
    if not m:
        raise ValueError("Уточните одно значение: "+value[:100])
    result = Decimal((m[2] or m[1]).replace(" ","").replace(",","."))
    lo, hi = BOUNDS[key]
    if not lo <= result <= hi:
        raise ValueError(f"Допустимые границы: {lo}…{hi}")
    return int(result) if result==int(result) else float(result)


def invalid_characters(text):
    return any(category(c) in {"Cc","Cf","Cs","Zl","Zp"} and c not in "\r\n" for c in text)


def clauses(text):
    """Accept only explicit short sentences; never infer sex or income from a name."""
    for token in re.split(r"[;\r\n]+|\.\s+", text.strip().rstrip(".")):
        token = token.strip()
        if not token:
            continue
        if ":" in token:
            yield token
            continue
        job = re.fullmatch(r"(Он|Она)\s+[—–-]\s+(.+)",token,re.I)
        if job:
            yield "пол:" + ("женский" if job[1].lower()=="она" else "мужской")
            token = "профессия:" + job[2]
        elif re.fullmatch("жив[её]т в Киеве",token,re.I):
            token = "город:Киев"
        else:
            for pattern,label in (("любит ","хобби"),("хочет ","цель"),("мечтает ","цель"),("не хочет ","ограничение")):
                if token.casefold().startswith(pattern):
                    token = label + ":" + (token if label=="ограничение" else token[len(pattern):])
                    break
        if re.search(r"(?i)(?:,|\sи|\sно)\s*(?:она |он )?(?:любит|хочет|жив[её]т|мечтает)\b",token):
            raise ValueError("Разделите факты точкой или точкой с запятой")
        yield token


def parse(text):
    if not isinstance(text,str) or not 8 <= len(text) <= 2200 or invalid_characters(text):
        raise ValueError("Нужно одно описание без управляющих символов")
    text = re.sub(r"^(?:Создай|Добавь) (?:персонажа )?", "", text.strip(),flags=re.I)
    text = re.sub(r"^("+NAMES+r"),\s*(\d{1,3}(?:,\s*нет,?\s*\d{1,3})?)\s*(?:лет|года|год)\b",
                  r"имя: \1; возраст: \2", text)
    found = {}
    for token in clauses(text):
        label, sep, value = token.partition(":")
        key = LABELS.get(label.casefold().strip())
        value = value.strip()
        if (not sep or not key or not value or len(value)>260 or
                re.search(r"(?i)\b(?:или|либо)\b|[?]|[\u202a-\u202e\u2066-\u2069]",value)):
            raise ValueError("Непонятное или спорное условие: "+token[:120])
        if key in found:
            raise ValueError("Два значения поля: "+label)
        if key in BOUNDS:
            value = number(value,key)
        if key=="name" and not re.fullmatch(NAMES,value):
            raise ValueError("Уточните русское имя")
        if key in ("sex","city","schedule"):
            value = {"sex":SEX,"city":CITIES,"schedule":SCHEDULE}[key].get(value.casefold())
            if not value:
                raise ValueError("Нет такого значения: "+label)
        if key=="district" and not re.fullmatch("[a-z_]{2,64}",value):
            raise ValueError("Нужен ID района в действующем городе")
        if key=="field" and not re.fullmatch("[a-z_]{2,40}",value):
            raise ValueError("Укажите ID направления из R6")
        if key=="profession" and (len(value)>80 or re.search(r'\d|(?i:\bне\b|без оплаты)',value)):
            raise ValueError("Уточните профессию или укажите «нет»")
        found[key]=value
    missing = [k for k in ["name","age","sex","profession","goal"] if k not in found]
    if missing:
        raise ValueError("Не хватает: "+", ".join(missing))
    if found["profession"].casefold()=="нет" and (found.get("wage") or found.get("schedule") or found.get("field")):
        raise ValueError("Оклад или график без работы")
    if found.get("schedule")=="freelance" and found.get("wage"):
        raise ValueError("Доход от заказов отдельно от оклада")
    if found.get("city","kyiv")!="kyiv" and "district" not in found:
        raise ValueError("Уточните район вне Киева")
    banned, aim = found.get("constraint","").casefold(),found["goal"].casefold()
    no_business = re.search(r"\b(?:не (?:хочу |хочет |нужно )?откры|без (?:своего |своей )?(?:бизнес|фирм|дела))",banned)
    venture = re.search(r"(?<!не )открыть (?:свою |свой |своё )?(?:фирму|бизнес|дело)",aim)
    if no_business and venture:
        raise ValueError("Желание и ограничение конфликтуют")
    return found


def outline(f):
    return {"имя":f["name"],"пол": "она" if f["sex"]=="female" else "он",
            "работа":f["profession"],"цель":f["goal"],
            **{k:f[v] for k,v in [("ограничение","constraint"),("характер","nature"),("хобби","hobby")] if v in f}}


EDITS = {"имя":"name","рост":"portrait.appearance.height_cm","оклад":"wage","возраст":"age",
         "наличные":"cash","энергия":"body.energy","здоровье":"body.health","настроение":"body.mood",
         "навык":"skill","хобби":"portrait.daily_life.hobbies","манера речи":"portrait.personality.speech_style"}


def edit(card, text, locks=()):
    if not isinstance(text,str) or invalid_characters(text) or "\n" in text or "\r" in text:
        raise ValueError("Одна правка одной строкой")
    if card.get("real") is not False:
        raise ValueError("Редактировать можно только вымышленного героя")
    m = re.fullmatch(r"(?:(?:измени|поменяй|укажи)\s+)?(?:только\s+)?("
                     +"|".join(EDITS)+r")(?:\s*:\s*|\s+(?:на\s+)?)([^;\n]{1,140})",text.strip().rstrip("."),re.I)
    if not m:
        raise ValueError("Нужно ровно одно поле и новое значение")
    key, value = m[1].casefold(),m[2].strip()
    path = EDITS[key]
    if any(path==lock or path.startswith(lock+".") for lock in locks):
        raise ValueError("Поле закреплено")
    if key=="имя":
        if not re.fullmatch(NAMES,value):
            raise ValueError("Уточните имя")
    elif key in ("хобби","манера речи"):
        if (not value or re.search(r"[:?\d]|(?i:\b(?:или|измени|поменяй|заодно)\b)",value)
                or re.search(r"\b(?:и|а|также)\s+(?:"+"|".join(EDITS)+r")\b",value,re.I)):
            raise ValueError("Неоднозначная правка")
        if key=="хобби":
            value=[value]
    else:
        value=number(value,"height" if key=="рост" else path.split(".")[-1])
    if path=="wage" and value and (not card.get("profession") or card.get("occupation",{}).get("schedule")=="freelance"):
        raise ValueError("Оклад несовместим с занятостью")
    other = deepcopy(card)
    node = other
    for part in path.split(".")[:-1]:
        node=node[part]
    last=path.split(".")[-1]
    prev=node[last]
    if prev==value:
        raise ValueError("Значение уже установлено")
    node[last]=value
    return other, (path,prev,value)
