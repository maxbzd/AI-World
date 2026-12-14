#!/usr/bin/env python3
"""Проверка атласа вместе с базовым каталогом без сети и временных файлов."""
import argparse
import io
import json
import re
import sys
import tomllib
import zipfile
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

# В режиме -I каталог скрипта не входит в sys.path.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_initiative_needs as base

ATLAS = base.ROOT / "data/initiative-needs-atlas"
CITIES = {
    "lviv": ("Львов", "UA"),
    "prague": ("Прага", "CZ"),
    "istanbul": ("Стамбул", "TR"),
    "tbilisi": ("Тбилиси", "GE"),
}


def check_cities():
    config = tomllib.loads((base.ROOT / "data/world/migration.toml").read_text("utf-8"))
    maps = (base.ROOT / "docs/CITIES.md").read_text("utf-8")
    pairs = [(cells[1].strip(), cells[2].strip()) for row in maps.splitlines()
             if row.startswith("|") and len(cells := row.split("|")) >= 4]
    for city, (label, country) in CITIES.items():
        codes = [c["country"] for c in config["city"] if c["id"] == city]
        names = [name for name, slug in pairs if slug == city]
        if codes != [country] or names != [label]:
            raise ValueError(f"{city}: не совпадают migration.toml и docs/CITIES.md")


def read_json(folder, filename):
    return base.decode((folder / filename).read_text("utf-8"), str(folder / filename))


def merge(directory):
    # Тот же валидатор проверяет обе границы: добавка не может исправить
    # неполную базу, а повторы между каталогами видны лишь после объединения.
    original = base.validate(base.CATALOG)
    old = read_json(base.CATALOG, "sources.json")
    new = read_json(directory, "sources.json")
    if not isinstance(new, list) or not new:
        raise ValueError("sources.json: нужен непустой массив")
    left = (base.CATALOG / "needs.jsonl").read_text("utf-8").removesuffix("\n")
    right = (directory / "needs.jsonl").read_text("utf-8")
    # zipfile.Path даёт интерфейс каталога для base.validate без записи на диск.
    with zipfile.ZipFile(io.BytesIO(), "w") as catalog:
        catalog.writestr("schema.json", (base.CATALOG / "schema.json").read_bytes())
        catalog.writestr("sources.json", json.dumps(old + new))
        catalog.writestr("needs.jsonl", left + "\n" + right)
        rows = base.validate(zipfile.Path(catalog))
    return rows, rows[len(original):], old, new


def check_size(value, limit, field):
    if len(value) > limit:
        raise ValueError(f"{field}: больше {limit} символов")


def check_lengths(row):
    game, item = row["game"], row["id"]
    for key in ("id", "source_id"):
        check_size(row[key], 64, f"{item}.{key}")
    check_size(row["signal"], 240, f"{item}.signal")
    check_size(game["visible_when"], 180, f"{item}.visible_when")
    # Самое длинное название направления и резервный метод local_idea.
    check_size(f"Соседский проект · {row['topic']} · {row['audience']}", 64, f"{item}.title")
    check_size(f"{game['check']} {game['constraints']}", 240, f"{item}.method")


def document(url):
    # Другой фрагмент той же страницы не является новым источником.
    parsed = urlsplit(url)
    return parsed.hostname, parsed.port or 443, parsed.path.rstrip("/"), parsed.query


def check_dates(meta, published, item):
    period, checked = meta["period"], meta["checked"]
    if (not re.fullmatch(r"[0-9]{4}(-[0-9]{2}(-[0-9]{2})?)?", period)
            or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", checked)
            or len(published) != 10):
        raise ValueError(f"{item}: неверный формат периода или даты")
    if meta["basis"] not in ("data", "report"):
        raise ValueError(f"{item}: неизвестное основание периода")
    if meta["basis"] == "report" and not published.startswith(period):
        raise ValueError(f"{item}: срез из публикации должен совпадать с датой выпуска")
    try:
        start = date.fromisoformat(period + "-01" * (2 - period.count("-")))
        issue = date.fromisoformat(published)
        visit = date.fromisoformat(checked)
    except ValueError as exc:
        raise ValueError(f"{item}: некорректная дата") from exc
    if not date(1900, 1, 1) <= start <= issue <= visit <= date.today():
        raise ValueError(f"{item}: нарушен порядок period ≤ published ≤ checked ≤ сегодня")


def check_evidence(rows, old, new, table):
    ids = {row["id"] for row in rows}
    if not isinstance(table, dict) or set(table) != ids:
        raise ValueError("evidence.json: нужна ровно одна запись на каждую задачу атласа")
    urls = {document(s["url"]) for s in old}
    facts = []
    for source in new:
        sid = source["id"]
        key = document(source["url"])
        if key in urls:
            raise ValueError(f"{sid}: повтор URL документа")
        urls.add(key)
        for field, limit in (("title", 300), ("publisher", 180), ("url", 2048)):
            check_size(source[field], limit, f"{sid}.{field}")
        covered = {r["city"] for r in rows if r["source_id"] == sid}
        if not covered <= CITIES.keys() or set(source["cities"]) != covered:
            raise ValueError(f"{sid}: неверные города источника")
        for item, citation in source["evidence"].items():
            meta = table[item]
            base.record(meta, item, {"required": ("period", "basis", "unit", "checked")})
            check_dates(meta, source["published"], item)
            check_size(meta["unit"], 120, f"{item}.unit")
            check_size(citation["locator"], 300, f"{item}.locator")
            check_size(citation["fact"], 400, f"{item}.fact")
            base.check_distinct(facts, citation["fact"], "fact", item)


def select(rows, city, year):
    return [r for r in rows if (city is None or r["city"] == city)
            and (year is None or r["available_year"] <= year)]


def validate(directory=ATLAS):
    check_cities()
    merged, rows, old, new = merge(directory)
    check_evidence(rows, old, new, read_json(directory, "evidence.json"))
    for row in rows:
        check_lengths(row)
    for city in CITIES:
        local = select(rows, city, None)
        if len(local) < 10 or len({r["source_id"] for r in local}) < 3:
            raise ValueError(f"{city}: нужно хотя бы 10 задач и 3 источника")
        if not 0 < len(select(local, None, 2019)) < len(local):
            raise ValueError(f"{city}: нужны задачи к началу 2019 года и позднее")
    return merged


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=ATLAS)
    parser.add_argument("--year", type=int, help="год для сводки или выбора")
    parser.add_argument("--city", help="точный ключ города для пробного выбора")
    args = parser.parse_args()
    if args.year is not None and not 1 <= args.year <= 9999:
        parser.error("--year: от 1 до 9999")
    if args.city is not None and not re.fullmatch(r"[a-z][a-z0-9_]*", args.city):
        parser.error("--city: нужен ключ города")
    try:
        pool = select(validate(args.directory), args.city, args.year)
    except (OSError, ValueError, KeyError, TypeError, re.error) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"OK: задач {len(pool)}, источников {len({r['source_id'] for r in pool})}, "
          f"тем {len({r['topic'] for r in pool})}")
    if args.city is None:
        for city in CITIES:
            local = select(pool, city, None)
            print(f"{city}: задач {len(local)}, источников {len({r['source_id'] for r in local})}")
    elif pool:
        # Детерминированный пример, а не имитация предпочтений жителя.
        row = min(pool, key=lambda r: r["id"])
        print(f"{row['id']} (с {row['available_year']}): {row['problem']}")
    else:
        print("Нет местных задач для выбора.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
