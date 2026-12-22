"""Wayback Machine availability API (archive.org/wayback/available): ближайший снимок страницы к дате 2019.
Хост web.archive.org (CDX и сами снимки) для прокси недоступен (сброс соединения), поэтому здесь только
метаданные: URL ближайших снимков. Содержимое снимков не загружается.
Результат: cache/wayback_snapshots.json
"""
from __future__ import annotations

import json

from common import CACHE, Blocked, get, note_blocked

PAGES = [
    "ukrstat.gov.ua/operativ/operativ2019/ct/cn_rik/cn_u/ipc_rik_u2019.htm",
    "https://www.numbeo.com/cost-of-living/in/Kiev",
    "https://www.numbeo.com/cost-of-living/in/Kiev?displayCurrency=UAH",
    "https://kyivmetro.com.ua",
]


def main() -> int:
    out = {}
    try:
        for p in PAGES:
            txt = get("https://archive.org/wayback/available", {"url": p, "timestamp": "20190115"})
            out[p] = json.loads(txt).get("archived_snapshots", {})
    except Blocked as e:
        note_blocked("archive.org", str(e))
        return 1
    (CACHE / "wayback_snapshots.json").write_text(json.dumps(out, indent=1, sort_keys=True))
    for k, v in out.items():
        print(k, "->", v.get("closest", {}).get("url"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
