"""Два строго полных набора JSONL, парное сравнение без выбрасывания брака."""

import hashlib
import json
from pathlib import Path

from .cards import CITIES, COUNTRIES, JOBS, LANGUAGES
from .scoring import evaluate

PROTOCOL = 2
MAX_LINE_BYTES = 1024 * 1024


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"повтор ключа {key!r}")
        result[key] = value
    return result


def invalid_number(value):
    raise ValueError(f"не число JSON: {value}")


def read_rows(path, cases):
    result = {}
    with Path(path).open("rb") as stream:
        lines = iter(lambda: stream.readline(MAX_LINE_BYTES + 1), b"")
        for n, raw in enumerate(lines, 1):
            try:
                if len(raw) > MAX_LINE_BYTES:
                    raise ValueError("строка длиннее 1 МиБ")
                row = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_keys,
                                 parse_constant=invalid_number)
                # Также отсекаем 1e999 (inf) и одиночные суррогаты \ud800.
                json.dumps(row, ensure_ascii=False, allow_nan=False).encode("utf-8")
                if not isinstance(row, dict) or not isinstance(row.get("id"), str):
                    raise ValueError("требуется объект со строковым id")
                key = row["id"]
                if key not in cases:
                    raise ValueError(f"чужой ID {key!r}")
                if key in result:
                    raise ValueError(f"повтор ID {key!r}")
                result[key] = row
            except (ValueError, RecursionError) as exc:
                raise ValueError(f"{path}:{n}: {exc}") from exc
    missing = cases.keys() - result.keys()
    if missing:
        raise ValueError(f"{path}: пропущены ID: {', '.join(sorted(missing))}")
    return result


def paired(pairs):
    """Клетки включают все ID. Разность долей в процентных пунктах, не проценты прироста."""
    both = sum(a and b for a, b in pairs)
    a_only = sum(a and not b for a, b in pairs)
    b_only = sum(b and not a for a, b in pairs)
    n = len(pairs)
    return {
        "n": n, "both": both, "a_only": a_only, "b_only": b_only,
        "neither": n - both - a_only - b_only,
        "delta_pp": round(100 * (b_only - a_only) / n, 2),
    }


def summary(rows):
    stats = paired([(row["A"]["ok"], row["B"]["ok"]) for row in rows])
    for side in "AB":
        stats[side] = {
            key: sum(row[side][key] for row in rows)
            for key in ("ok", "facts", "total", "schema")
        }
    return stats


def fingerprint(cases):
    """Порядок файлов не важен. Правила, исходники и каталог должны быть теми же."""
    spec = {
        "protocol": PROTOCOL,
        "cases": [(case.prompt(), case.split, case.labels) for _, case in sorted(cases.items())],
        "catalog": [CITIES, sorted(COUNTRIES), sorted(LANGUAGES), sorted(JOBS)],
    }
    canonical = json.dumps(spec, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def compare(cases, a, b):
    rows = []
    for key, case in cases.items():
        row = {"id": key}
        for side, source in (("A", a), ("B", b)):
            row[side] = evaluate(case, source[key])
            row[side]["artificial"] = source[key].get("artificial") is True
        rows.append(row)
    groups, channels = {}, {}
    for split in sorted({case.split for case in cases.values()}):
        part = [row for row in rows if row["A"]["split"] == split]
        for mode in ("create", "edit"):
            subset = [row for row in part if row["A"]["mode"] == mode]
            groups[f"{split}/{mode}"] = summary(subset)
        for side in "AB":
            # Внутри набора сравниваем по семье. Правки не являются парами текст/голос.
            families = {}
            for row in part:
                result = row[side]
                if result["mode"] == "create":
                    families.setdefault(result["family"], {})[result["channel"]] = result["ok"]
            channels[f"{split}/{side}"] = {
                **paired([(p["text"], p["voice"]) for p in families.values()]),
                "text_only": [k for k, p in families.items() if p["text"] and not p["voice"]],
                "voice_only": [k for k, p in families.items() if p["voice"] and not p["text"]],
            }
    return {
        "protocol": PROTOCOL,
        "benchmark_sha256": fingerprint(cases),
        "artificial_rows": {s: sum(row[s]["artificial"] for row in rows) for s in "AB"},
        "groups": groups, "channels": channels, "rows": rows,
    }


def compact(result):
    state = "OK" if result["ok"] else ",".join(result["errors"])
    # Незнакомый путь может содержать управляющие символы из входного файла.
    state = json.dumps(state, ensure_ascii=False)[1:-1]
    blocks = f' +{result["blocks"]}/6' if result["mode"] == "create" else ""
    return f'{result["facts"]}/{result["total"]}{blocks} {state}'


def render(report, details=True):
    flags, n = report["artificial_rows"], len(report["rows"])
    yield f'Помечено как искусственные: A {flags["A"]}/{n}, B {flags["B"]}/{n}'
    if details:
        yield "ID         язык  A: факты +блоки, ошибки | B: факты +блоки, ошибки"
        for row in report["rows"]:
            a, b = row["A"], row["B"]
            yield f'{row["id"]:10} {a["lang"]}  {compact(a)} | {compact(b)}'
    yield "Часть/режим   N   зачёты A:B    факты A:B    оба/только A/только B/ни один   B−A п.п."
    for key, g in report["groups"].items():
        a, b = g["A"], g["B"]
        yield (
            f'{key:14} {g["n"]:2}  {a["ok"]:2}:{b["ok"]:<2}   '
            f'{a["facts"]}/{a["total"]}:{b["facts"]}/{b["total"]}    '
            f'{g["both"]}/{g["a_only"]}/{g["b_only"]}/{g["neither"]}    {g["delta_pp"]:+.2f}'
        )
    yield "Создание по семьям: оба / только текст / только диктовка / ни один; диктовка−текст"
    for key, g in report["channels"].items():
        yield (
            f'{key:10} {g["both"]}/{g["a_only"]}/{g["b_only"]}/{g["neither"]} '
            f'{g["delta_pp"]:+.2f} п.п.; текст: {",".join(g["text_only"]) or "—"}; '
            f'диктовка: {",".join(g["voice_only"]) or "—"}'
        )
