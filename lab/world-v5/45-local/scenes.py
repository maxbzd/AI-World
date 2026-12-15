"""Ask only for narrative fragments. All hard facts stay outside model output."""
from __future__ import annotations
import re
import json
from studio import compact

BLOCKS = {
    "memory": "Одна сцена из детства, связанная с нынешней целью: предмет, действие, последствие.",
    "choice": "Сегодняшний поступок ради цели: маленький бытовой выбор между двумя делами и цена выбора.",
}


def compose_request(facts, block, seed, error=None):
    messages = [{"role":"system","content":
        "Ты русский прозаик. Опиши вымышленного человека от третьего лица. "
        "Нужны два коротких предложения по-русски (18–33 слова) без заголовка. "
        "Не называй возраст, города, цифры, зарплату. Не меняй работу и цель."},
        {"role":"user","content":compact(facts)+"\n"+BLOCKS[block]+
         (" Исправь только эту сцену: "+error if error else "")}]
    return dict(messages=messages,temperature=.45,seed=seed,max_tokens=180,
                stop=["\n\n"],repeat_penalty=1.08)


def problem(row, facts, earlier=""):
    if row.get("error"):
        return row["error"]
    if row.get("finish")!="stop" or not isinstance(row.get("text"),str):
        return "Нет законченного текста"
    value = row["text"].strip()
    if not 55 <= len(value) <= 460 or len(value.split())<10 or not value.endswith((".", "!", "?", "…", "»")):
        return "Нужны законченные фразы"
    if re.search(r'[^А-Яа-яЁёІіЇїЄє\s.,;:!?«»—–…()\-„“”"’]',value):
        return "Только русская проза без цифр и пометок"
    if re.search(r"(?i)бизнес|продаж[аиу]|сво[юяёй] (?:компани|фирм|студию)|стартап|монетиз|предпринимат|перееха|изменил[аи]? професси|уволил|рубл|доллар|грив|Киев|Москв|Праге|Берлин|Одесс|Париж|Петербург",value):
        return "Не добавляй финансовых и географических фактов, смену работы или фирму"
    words = value.lower().split()
    parts = [tuple(words[i:i+4]) for i in range(len(words)-3)]
    if len(set(parts)) != len(parts) or (earlier and len(set(words) & set(earlier.lower().split()))/len(set(words))>.63):
        return "Устрани повторы"
    if re.search(r"(?i)(?:\bя\b|как языковая|я не могу|вот (?:сцена|пример)|описание:|\bвыберите\b)",value):
        return "Только сцена, от третьего лица"
    return ""


def generate(ask, facts, seed, retries=1, on_step=None):
    if retries not in (0,1):
        raise ValueError("Предел — один повтор каждого блока")
    parts, log = {}, []
    for b, key in enumerate(BLOCKS):
        error = None
        for attempt in range(retries+1):
            body = compose_request(facts,key,seed+10*b+attempt,error)
            row = ask(body)
            error = problem(row,facts,parts.get("memory",""))
            log.append(dict(row,block=key,attempt=attempt,problem=error))
            if on_step:
                on_step(log[-1])
            if not error:
                parts[key] = row["text"].strip()
                break
            if row.get("error"):
                break
    return parts,log
