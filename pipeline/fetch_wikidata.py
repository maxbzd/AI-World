"""Wikidata SPARQL: население районов Киева (P1082) с датой (P585 qualifier, если есть).
Результат: cache/wikidata_districts.json. Википедия API (en/uk) при проверке отвечала 429 - не используется.
"""
from __future__ import annotations

import json

from common import CACHE, Blocked, get, note_blocked
from fetch_overpass import match_district

SPARQL = """
SELECT ?d ?dLabel ?pop ?time WHERE {
  ?d wdt:P131 wd:Q1899 ; wdt:P31/wdt:P279* wd:Q15284 .
  ?d p:P1082 ?st . ?st ps:P1082 ?pop .
  OPTIONAL { ?st pq:P585 ?time }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en,uk". }
}"""
SPARQL2 = """
SELECT ?d ?dLabel ?pop ?time WHERE {
  ?d wdt:P131 wd:Q1899 . ?d p:P1082 ?st . ?st ps:P1082 ?pop .
  OPTIONAL { ?st pq:P585 ?time }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en,uk". }
}"""


def pick_latest(rows: list[dict]) -> dict[str, dict]:
    """Для каждого района Киева берём самое свежее значение населения."""
    best: dict[str, dict] = {}
    for r in rows:
        did = match_district(r["dLabel"]["value"])
        if not did:
            continue
        t = r.get("time", {}).get("value", "")
        if did not in best or t > best[did]["time"]:
            best[did] = {"pop": float(r["pop"]["value"]), "time": t, "label": r["dLabel"]["value"], "qid": r["d"]["value"].rsplit("/", 1)[-1]}
    return best


def main() -> int:
    try:
        txt = get("https://query.wikidata.org/sparql", {"query": SPARQL2, "format": "json"})
    except Blocked as e:
        note_blocked("query.wikidata.org", str(e))
        return 1
    rows = json.loads(txt)["results"]["bindings"]
    best = pick_latest(rows)
    (CACHE / "wikidata_districts.json").write_text(json.dumps(best, ensure_ascii=False, indent=1, sort_keys=True))
    print(len(rows), "строк;", {k: (v["pop"], v["time"][:10]) for k, v in best.items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
