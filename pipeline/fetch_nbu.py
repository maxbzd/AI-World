"""Официальный курс НБУ USD/UAH (и EUR) на 1-е число каждого месяца 2019-2022.
API: https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange?valcode=USD&date=YYYYMMDD&json
Результат: cache/nbu_fx.json  {"USD": {"2019-01-01": 27.68, ...}, "EUR": {...}}
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

from common import CACHE, Blocked, get, note_blocked

URL = "https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange"


def month_starts(y0: int = 2019, y1: int = 2022):
    return [(y, m) for y in range(y0, y1 + 1) for m in range(1, 13)]


def parse_rate(text: str) -> float | None:
    arr = json.loads(text)
    return float(arr[0]["rate"]) if arr else None


def fetch_one(args):
    cur, y, m = args
    d = f"{y}{m:02d}01"
    return cur, f"{y}-{m:02d}-01", parse_rate(get(URL, {"valcode": cur, "date": d, "json": ""}))


def main() -> int:
    jobs = [(c, y, m) for c in ("USD", "EUR") for y, m in month_starts()]
    res: dict[str, dict[str, float | None]] = {"USD": {}, "EUR": {}}
    try:
        with ThreadPoolExecutor(4) as ex:
            for cur, d, r in ex.map(fetch_one, jobs):
                res[cur][d] = r
    except Blocked as e:
        note_blocked("bank.gov.ua", str(e))
        return 1
    (CACHE / "nbu_fx.json").write_text(json.dumps(res, indent=1, sort_keys=True))
    print(f"НБУ: USD {len(res['USD'])} точек, 2019-01-01={res['USD']['2019-01-01']}, 2022-12-01={res['USD']['2022-12-01']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
