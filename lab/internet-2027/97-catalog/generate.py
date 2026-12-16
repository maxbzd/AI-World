"""Regenerate the simulation's immutable catalogue and acceptance trace; no network."""
import argparse
import csv
import datetime as dt
import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CATALOG = ROOT / "docs/internet-2027/CATALOG.md"
PLATFORMS = ROOT / "docs/initiatives/world-v7-social/PLATFORMS.md"
DEST = ROOT / "core/src/catalog/v1.json"
SEVEN = ["x", "threads", "instagram", "tiktok", "youtube", "telegram", "discord"]
# Bounds for the simulation, NOT a list of precise launch dates. See dates.md.
BY = dict(x="2006", threads="2023-07-05", instagram="2010-10-06",
          tiktok="2018-08-02", youtube="2005-05", telegram="2013-08-14", discord="2015-05")
EXT = {"x": ("2023-07-24", "Twitter"),
       "youtube": ("2020-09", "YouTube Shorts|Shorts|Ютуб Шортс|Шортс")}


def threshold(when):
    """Do not invent a month/day for a source with only year/month precision."""
    if not when:
        return None
    if len(when) == 4:
        d = dt.date(int(when) + 1, 1, 1)
    elif len(when) == 7:
        d = dt.date.fromisoformat(when + "-01")
        d = (d + dt.timedelta(days=31)).replace(day=1)
    else:
        d = dt.date.fromisoformat(when)
    return d.isoformat()


def rows(path):
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.startswith("| ") and line.endswith("|"):
            yield n, [c.strip() for c in line[1:-1].split("|")]


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def build():
    groups = {}
    for n, (names, _, tasks) in rows(CATALOG):
        if names != "Названия для витрины":
            for name in names.split(", "):
                groups.setdefault(name, []).append((n, tasks))
    platforms = {}
    reserved = {}
    for n, cells in rows(PLATFORMS):
        if cells[0] in ("Постоянный ключ", "Приложение"):
            continue
        name, check = cells[-2:]
        require(name in groups and name not in platforms, name)
        platforms[name] = (n, check)
        if len(cells) == 3:
            reserved[name] = cells[0]
    require(list(reserved.values()) == SEVEN, "Confirm №81's IDs before changing PLATFORMS")
    require(len(groups) == 79 and len(platforms) == 21, "Review added/removed products")
    with (HERE / "keys.tsv").open(encoding="utf-8", newline="") as f:
        keys = list(csv.DictReader(f, delimiter="\t"))
    require([r["name"] for r in keys] == list(groups), "Check keys and CATALOG order")
    require(len({r["check"] for r in keys}) == len(keys), "Duplicate check")
    output, index = [], {}
    report = ["# Проверка имён · версия 1 (создано generate.py)", "",
              "Это **спецификация допуска**, не обещание работающих сервисов. "
              "На базе №97 ни одна из следующих механик не аттестована вместе с реальным приложением. "
              "Последняя колонка показывает обязательную недостающую проверку для каждого имени. "
              "Для связанных с PLATFORMS действует полное условие оттуда, не только краткая метка.",
              "", "Даты и точность: [источники](dates.md). — = неизвестно. "
              "Два упоминания YouTube учитываются одним ключом; формат Shorts отдельным каналом не является.",
              "", "| Ключ | Имя | Задачи | PLATFORMS | Известно к | Недостающая проверка |",
              "|---|---|---|---|---|---|"]
    for row in keys:
        name, key = row["name"], row["key"]
        require(all(row.values()) and re.fullmatch(r"[a-z][a-z0-9_]*", key), row)
        require(not key.startswith("work_") and reserved.get(name, key) == key, key)
        if key in SEVEN:
            require(reserved.get(name) == key, key)
        aliases = row["aliases"].split("|")
        secondary, label = EXT.get(key, (None, ""))
        formats = label.split("|") if key == "youtube" else []
        for alias in [key, name, *aliases, *formats]:
            norm = " ".join(alias.lower().split())
            token = (key, alias in formats)
            require(norm and index.setdefault(norm, token) == token, alias)
        output.append(dict(key=key, name=name, aliases=aliases, check=row["check"],
                           ru=row["ru"], uk=row["uk"], since=threshold(BY.get(key)),
                           app_id=1 + SEVEN.index(key) if key in SEVEN else None,
                           rename=threshold(secondary) if key == "x" else None,
                           old_name=label if key == "x" else None,
                           shorts_since=threshold(secondary) if formats else None,
                           formats=formats))
        tasks = ", ".join(f"[{t}](../../../docs/internet-2027/CATALOG.md#L{n})"
                          for n, t in groups[name])
        p = "—"
        if name in platforms:
            n, _ = platforms[name]
            p = f"[{'старт' if key in SEVEN else 'расширение'}](../../../docs/initiatives/world-v7-social/PLATFORMS.md#L{n})"
        report.append(f"| {key} | {name} | {tasks} | {p} | {BY.get(key, '—')} | {row['ru']} |")
    for path in (CATALOG, PLATFORMS):
        report += ["", f"{path.name}: `{hashlib.sha256(path.read_bytes()).hexdigest()}`"]
    require(len({r["key"] for r in output}) == len(output), "Duplicate key")
    data = "[\n" + ",\n".join(json.dumps(row, ensure_ascii=False) for row in output) + "\n]\n"
    return {DEST: data, HERE / "coverage.md": "\n".join(report) + "\n"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for path, payload in build().items():
        if args.check:
            require(path.read_text(encoding="utf-8") == payload, f"Regenerate {path}")
        else:
            path.write_text(payload, encoding="utf-8")
        print(path.relative_to(ROOT), len(payload.encode()), "bytes")
