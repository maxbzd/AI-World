"""Всемирный банк: Украина (UKR), CPI и инфляция, население.
API: https://api.worldbank.org/v2/country/UKR/indicator/<ID>?format=json&date=2015:2023&per_page=100
Результат: cache/worldbank_ukr.json {indicator_id: {year: value}}
"""
from __future__ import annotations

import json

from common import CACHE, Blocked, get, note_blocked

INDICATORS = {
    "FP.CPI.TOTL": "Индекс потребительских цен (2010=100), среднегодовой",
    "FP.CPI.TOTL.ZG": "Инфляция, ИПЦ, % г/г",
    "SP.POP.TOTL": "Население Украины",
    "NY.GDP.PCAP.CN": "ВВП на душу, текущие UAH",
    "PA.NUS.FCRF": "Официальный курс UAH/USD, среднегодовой",
}


def parse(text: str) -> dict[str, float]:
    meta, rows = json.loads(text)
    return {r["date"]: float(r["value"]) for r in (rows or []) if r["value"] is not None}


def main() -> int:
    out = {}
    try:
        for ind in INDICATORS:
            url = f"https://api.worldbank.org/v2/country/UKR/indicator/{ind}"
            out[ind] = parse(get(url, {"format": "json", "date": "2015:2023", "per_page": 100}))
    except Blocked as e:
        note_blocked("api.worldbank.org", str(e))
        return 1
    (CACHE / "worldbank_ukr.json").write_text(json.dumps(out, indent=1, sort_keys=True))
    for k, v in out.items():
        print(k, {y: v[y] for y in sorted(v) if "2018" <= y <= "2022"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
