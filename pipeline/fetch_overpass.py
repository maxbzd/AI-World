"""OpenStreetMap Overpass: число объектов инфраструктуры по районам Киева.
Районы = relation admin_level=10 внутри города Киев (relation 421866). Данные OSM - ТЕКУЩИЕ (не 2019):
годится для относительного распределения по районам, не для абсолютных цифр 2019 года.
Результат: cache/overpass_districts.json
"""
from __future__ import annotations

import json
import time

import requests

from common import CACHE, Blocked, get, note_blocked

# Первый рабочий зеркальный сервер используется; недоступные пишутся в BLOCKED_HOSTS.md.
MIRRORS = [
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass-api.de/api/interpreter",
]
KYIV_REL = 421866
AMENITIES = {
    "gym": '["leisure"="fitness_centre"]',
    "clinic": '["amenity"~"^(clinic|doctors)$"]',
    "hospital": '["amenity"="hospital"]',
    "dentist": '["amenity"="dentist"]',
    "pharmacy": '["amenity"="pharmacy"]',
    "barber": '["shop"~"^(hairdresser|barber)$"]',
    "cafe": '["amenity"="cafe"]',
    "restaurant": '["amenity"="restaurant"]',
    "supermarket": '["shop"="supermarket"]',
    "school": '["amenity"="school"]',
    "kindergarten": '["amenity"="kindergarten"]',
    "cinema": '["amenity"="cinema"]',
}
# Тот же id района, что в data/world/kyiv-2019/world.toml
DISTRICT_IDS = {
    "pecherskyi": ["Печерський", "Pechersk"], "shevchenkivskyi": ["Шевченківський", "Shevchenkivskyi"],
    "podilskyi": ["Подільський", "Podilskyi"], "holosiivskyi": ["Голосіївський", "Holosiivskyi"],
    "solomianskyi": ["Солом'янський", "Solomianskyi"], "obolonskyi": ["Оболонський", "Obolonskyi"],
    "dniprovskyi": ["Дніпровський", "Dniprovskyi"], "darnytskyi": ["Дарницький", "Darnytskyi"],
    "sviatoshynskyi": ["Святошинський", "Sviatoshynskyi"], "desnianskyi": ["Деснянський", "Desnianskyi"],
}


def match_district(name: str) -> str | None:
    n = name.replace("’", "'").replace("ʼ", "'").lower()
    for did, keys in DISTRICT_IDS.items():
        if any(k.lower().replace("’", "'") in n for k in keys):
            return did
    return None


def q(query: str) -> dict:
    last = None
    for m in MIRRORS:
        try:
            txt = get(m, data=query, timeout=120)
            if txt.lstrip().startswith("{"):
                return json.loads(txt)
            last = RuntimeError("не-JSON ответ от " + m)
        except Blocked as e:
            note_blocked(m.split("/")[2], str(e))
            last = e
        except requests.exceptions.HTTPError as e:
            last = e
    raise Blocked(str(last))


def count_query(area_ref: str) -> str:
    parts = [f'{area_ref}->.a;']
    for k, f in AMENITIES.items():
        parts.append(f'(nwr{f}(area.a););out count;')
    return "[out:json][timeout:120];" + "".join(parts)


def parse_counts(js: dict) -> list[int]:
    return [int(e["tags"]["total"]) for e in js["elements"] if e["type"] == "count"]


def main() -> int:
    out = {"source": "OSM Overpass (текущие данные)", "districts": {}, "citywide": {}, "failed_districts": []}
    try:
        js3 = q(count_query(f"rel({KYIV_REL});map_to_area"))
        out["citywide"] = dict(zip(AMENITIES, parse_counts(js3)))
        js = q(f'[out:json][timeout:60];rel({KYIV_REL});map_to_area->.k;rel(area.k)["admin_level"="10"]["boundary"="administrative"];out tags;')
    except Blocked as e:
        note_blocked("overpass (все зеркала)", str(e))
        return 1
    rels = {e["id"]: e["tags"].get("name:uk") or e["tags"].get("name") for e in js["elements"]}
    rels_en = {e["id"]: e["tags"].get("name:en", "") for e in js["elements"]}
    for rid, nm in rels.items():
        did = match_district(f"{nm} {rels_en[rid]}")
        if not did:
            print("не сопоставлен район:", rid, nm)
            continue
        try:
            js2 = q(count_query(f"rel({rid});map_to_area"))
            out["districts"][did] = dict(zip(AMENITIES, parse_counts(js2)), osm_relation=rid)
        except Blocked as e:  # зеркало перегружено (504): повторный запуск продолжит из кэша
            out["failed_districts"].append(did)
        time.sleep(1)
    (CACHE / "overpass_districts.json").write_text(json.dumps(out, indent=1, ensure_ascii=False, sort_keys=True))
    print("районов:", len(out["districts"]), "по городу:", out["citywide"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
