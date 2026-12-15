"""Независимая сверка заявленного каталога с конкретным файлом needs.jsonl."""
import json
from collections import defaultdict
from datetime import date
from pathlib import Path

DEFAULT = Path(__file__).resolve().parents[2] / "data" / "initiative-needs" / "needs.jsonl"
EPOCH = date(2019, 1, 1)
INTRO = {
    "venture": "Проверить спрос на платную помощь.",
    "research": "Сравнить два варианта решения.",
    "civic": "Собрать предложения жителей.",
    "art": "Показать пути участников на выставке.",
}


def fnv1a(data):
    h = 0xCBF29CE484222325
    for byte in data:
        h = ((h ^ byte) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return f"{h:016x}"


def catalogs(extra=()):
    result = {}
    for path in (DEFAULT, *extra):
        data = path.read_bytes()
        index = defaultdict(list)
        for line in data.decode("utf-8").splitlines():
            if line.strip():
                need = json.loads(line)
                index[(need["city"], need["problem"])].append(need)
        result[fnv1a(data)] = index
    return result


def verified_id(row, references):
    """Не доверяем одному ID или метке catalog_match во входной строке."""
    obs, h = row["observation"], row["hypothesis"]
    index = references.get(row["catalog"])
    if not isinstance(obs, dict) or index is None or h["track"] not in INTRO:
        return None
    candidates = []
    for n in index.get((row["city"], h["need"]), []):
        available = (date(n["available_year"], 1, 1) - EPOCH).days * 1440
        tail = n["game"]["check"] + " " + n["game"]["constraints"]
        if row["created"] >= available and h["method"] in (tail, INTRO[h["track"]] + " " + tail):
            candidates.append(n)
    if len(candidates) != 1:
        return None
    n, = candidates
    if (all(obs.get(k) == n[k] for k in ("id", "signal", "source_id", "available_year"))
            and h.get("check") == n["game"]["check"] and h.get("audience") == n["audience"]):
        return n["id"]
    return None
