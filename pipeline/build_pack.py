"""Сборка фрагментов пака из скачанных данных. НЕ трогает data/: пишет только в pipeline/out/.

  out/inflation.toml  - [inflation] 2019..2022, база 2019=1.0 (derived из CPI Всемирного банка)
  out/districts.toml  - weight районов по реальному населению (Wikidata), если найдено
  out/fx.csv          - курс НБУ USD/UAH, EUR/UAH на 1-е число месяца 2019-2022
  out/amenities.csv   - число объектов OSM по районам (справочно, текущие данные)
  out/REPORT.md       - что реально/выведено/осталось заглушкой
"""
from __future__ import annotations

import csv
import json
import math
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CACHE, OUT = ROOT / "cache", ROOT / "out"
PACK = ROOT.parent / "data" / "world" / "kyiv-2019"
DISTRICT_ORDER = ["pecherskyi", "shevchenkivskyi", "podilskyi", "holosiivskyi", "solomianskyi",
                  "obolonskyi", "dniprovskyi", "darnytskyi", "sviatoshynskyi", "desnianskyi"]


def inflation_anchors(cpi: dict[str, float], y0: int = 2019, y1: int = 2022) -> dict[int, float]:
    """Уровень цен на 1 января года Y, база y0=1.0.

    CPI Всемирного банка - среднегодовой. Среднегодовой уровень относится к середине года, значит на
    границу годов (1 января Y) уровень ~ геометрическое среднее avg(Y-1) и avg(Y). Нормируем на 1 января y0.
    """
    def jan1(y: int) -> float:
        return math.sqrt(cpi[str(y - 1)] * cpi[str(y)])

    base = jan1(y0)
    return {y: jan1(y) / base for y in range(y0, y1 + 1)}


def district_weights(pop: dict[str, float]) -> dict[str, float]:
    """Вес района = население / среднее население (сумма весов = числу районов)."""
    mean = sum(pop.values()) / len(pop)
    return {d: round(p / mean, 4) for d, p in pop.items()}


def _load(name: str):
    p = CACHE / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def write_inflation(wb) -> dict[int, float] | None:
    if not wb or "FP.CPI.TOTL" not in wb:
        return None
    a = inflation_anchors(wb["FP.CPI.TOTL"])
    lines = [
        "# Фрагмент для world.toml [inflation]. provenance = derived.",
        "# Источник: World Bank API, FP.CPI.TOTL (Украина, CPI 2010=100, среднегодовой), https://api.worldbank.org/v2/country/UKR/indicator/FP.CPI.TOTL",
        "# Метод: уровень на 1 января Y = sqrt(CPI[Y-1] * CPI[Y]), делённый на то же для 2019 (см. build_pack.inflation_anchors).",
        "# Значения CPI: " + ", ".join(f"{y}={wb['FP.CPI.TOTL'][str(y)]:.2f}" for y in range(2018, 2023)),
        "[inflation]",
    ]
    lines += [f"{y} = {v:.4f}" for y, v in a.items()]
    lines += ['', '# provenance = "derived"', 'source = "World Bank FP.CPI.TOTL UKR, geometric mid-year to Jan-1 interpolation"']
    # source/provenance не входят в схему BTreeMap<String,f64>, поэтому выносим в комментарий, а не в таблицу
    lines = [l for l in lines if not l.startswith(("source =", "# provenance"))]
    lines.append("# provenance = derived")
    (OUT / "inflation.toml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return a


def write_districts(wd) -> dict[str, float] | None:
    if not wd:
        return None
    pop = {d: v["pop"] for d, v in wd.items() if v["pop"] > 0}
    if len(pop) < 10:
        return None
    w = district_weights(pop)
    lines = ["# Фрагмент: weight районов = население / среднее. provenance = real (Wikidata P1082).",
             "# price_index здесь НЕ задан: реальных данных по ценам по районам нет, остаётся заглушка в паке."]
    for d in DISTRICT_ORDER:
        t = wd[d]["time"][:10] or "дата не указана"
        lines += ["", "[[district]]", f'id = "{d}"', f"weight = {w[d]}",
                  f"# население {wd[d]['pop']:.0f} ({t}), Wikidata {wd[d]['qid']}"]
    (OUT / "districts.toml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return w


def write_fx(nbu) -> int:
    if not nbu:
        return 0
    with open(OUT / "fx.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "usd_uah", "eur_uah"])
        for d in sorted(nbu["USD"]):
            w.writerow([d, nbu["USD"][d], nbu["EUR"].get(d)])
    return len(nbu["USD"])


def write_amenities(ov) -> None:
    if not ov or not ov.get("districts"):
        return
    keys = list(ov["citywide"])
    with open(OUT / "amenities.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["district", *keys])
        for d in DISTRICT_ORDER:
            if d in ov["districts"]:
                w.writerow([d, *[ov["districts"][d].get(k) for k in keys]])
        w.writerow(["CITY_TOTAL_QUERY", *[ov["citywide"][k] for k in keys]])


def pack_inventory() -> dict:
    inv = {}
    w = tomllib.loads((PACK / "world.toml").read_text(encoding="utf-8"))
    inv["world"] = w
    inv["items"] = tomllib.loads((PACK / "catalog.toml").read_text(encoding="utf-8"))["item"]
    inv["prof"] = tomllib.loads((PACK / "professions.toml").read_text(encoding="utf-8"))["profession"]
    return inv


def report(infl, weights, nfx, wb, nbu, ov, wd) -> str:
    inv = pack_inventory()
    w = inv["world"]
    items, prof = inv["items"], inv["prof"]
    ph_items = sum(i["provenance"] == "placeholder" for i in items)
    ph_prof = sum(p["provenance"] == "placeholder" for p in prof)
    L = ["# Отчёт пайплайна данных", "",
         "Пайплайн НЕ меняет пак; ниже статус каждого поля пака после слияния фрагментов из `pipeline/out/`.", "",
         "| Поле пака | Статус | Источник / комментарий |", "|---|---|---|"]
    if infl:
        L.append(f"| `world.inflation` 2019..2022 | **derived** | World Bank FP.CPI.TOTL UKR: {', '.join(f'{y}={v:.4f}' for y, v in infl.items())} (сейчас в паке 1.00/1.04/1.09/1.20) |")
    else:
        L.append("| `world.inflation` | placeholder | World Bank не получен |")
    if weights:
        L.append(f"| `district[].weight` (10 районов) | **real** | Wikidata P1082, самое свежее значение; веса = население / среднее: {weights} |")
    else:
        L.append("| `district[].weight` | placeholder | население районов не получено (Wikidata вернул население лишь для 4 из 10 районов: Деснянский, Печерский, Святошинский, Дарницкий, разные годы; смешивать не стали) |")
    L.append("| `district[].price_index` | placeholder | реальных цен по районам нет; OSM даёт только плотность объектов (`amenities.csv`, текущие данные, не 2019) - ориентир, не индекс цен |")
    L.append(f"| `fx` (новое, не в схеме пака) | **real** | НБУ, {nfx} месячных точек USD/EUR (`fx.csv`) |" if nfx else "| `fx` | нет | НБУ не получен |")
    for f in ("age_bands", "female_share", "homeowner_share", "mortality_a", "mortality_b", "net_wage_ratio",
              "savings_months_median", "savings_months_sigma", "standard_wage_uah", "premium_wage_uah"):
        L.append(f"| `demographics.{f}` | placeholder | нет источника в этом прогоне (Госстат ukrstat.gov.ua недоступен из-за TLS-ошибки сертификата) |")
    L.append("| `labor.find_rate_per_hour` | placeholder | нужен опросный источник (Госстат, ЛФС) |")
    L.append(f"| `catalog.item[]` ({len(items)} записей) | placeholder: {ph_items} | цены на товары не получены: Госстат, Wayback-снимки и портал открытых данных Киева недоступны (BLOCKED_HOSTS.md) |")
    L.append(f"| `professions.profession[].wage_median` ({len(prof)} записей) | placeholder: {ph_prof} | зарплаты - Госстат; недоступен |")
    L += ["", "## Что реально получено", ""]
    if nbu:
        L.append(f"- НБУ USD/UAH на 2019-01-01 = {nbu['USD']['2019-01-01']}, 2022-01-01 = {nbu['USD']['2022-01-01']}, 2022-12-01 = {nbu['USD']['2022-12-01']}.")
    if wb:
        c = wb["FP.CPI.TOTL.ZG"]
        L.append("- Инфляция ИПЦ г/г (World Bank): " + ", ".join(f"{y}: {c[str(y)]:.2f}%" for y in range(2019, 2023)) + ".")
    if ov and ov.get("citywide"):
        L.append(f"- OSM (текущие данные) по городу: {ov['citywide']}; по районам получено: {len(ov.get('districts', {}))}.")
    L += ["", "## Ограничения", "",
          "- CPI среднегодовой, поэтому якорь 1 января - интерполяция (геометрическое среднее соседних лет), не измерение.",
          "- OSM отражает сегодняшнее состояние, не 2019 год.",
          "- Цены на конкретные товары и зарплаты остаются заглушками: нужен Госстат/Wayback, которые недоступны."]
    return "\n".join(L) + "\n"


def main() -> None:
    OUT.mkdir(exist_ok=True)
    wb, nbu, ov, wd = (_load(n) for n in ("worldbank_ukr.json", "nbu_fx.json", "overpass_districts.json", "wikidata_districts.json"))
    infl = write_inflation(wb)
    weights = write_districts(wd)
    nfx = write_fx(nbu)
    write_amenities(ov)
    (OUT / "REPORT.md").write_text(report(infl, weights, nfx, wb, nbu, ov, wd), encoding="utf-8")
    print("inflation", infl, "\nweights", weights, "\nfx", nfx)


if __name__ == "__main__":
    main()
