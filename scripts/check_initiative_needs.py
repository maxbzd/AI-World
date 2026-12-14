#!/usr/bin/env python3
"""Offline check of the AI World initiative catalog (Python 3.11+, stdlib only)."""
import argparse
import json
import re
import sys
import tomllib
import unicodedata
from collections import Counter
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "data/initiative-needs"
REQUIRED_TOPICS = {
    "быт", "культура", "образование", "труд", "транспорт", "малый бизнес",
    "доступность", "одиночество",
}


def unique_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON key: {key!r}")
        obj[key] = value
    return obj


def decode(text, where):
    try:
        return json.loads(text, object_pairs_hook=unique_keys)
    except ValueError as exc:
        raise ValueError(f"{where}: {exc}") from exc


def engine_keys():
    migration = tomllib.loads((ROOT / "data/world/migration.toml").read_text("utf-8"))
    cities = {city["id"] for city in migration["city"]}
    life = (ROOT / "core/src/life.rs").read_text("utf-8")
    subjects = re.search(r"pub const SUBJECTS:.*?=\s*&\[(.*?)\];", life, re.S)
    if not subjects:
        raise ValueError("core/src/life.rs: cannot find SUBJECTS")
    skills = set(re.findall(r'\(\s*"([a-z0-9_]+)"\s*,', subjects[1]))
    if not skills or not cities:
        raise ValueError("empty engine key set")
    return cities, skills


def record(obj, where, definition, nested=()):
    """Every property is required. Non-text fields are checked by the caller."""
    if not isinstance(obj, dict):
        raise ValueError(f"{where}: expected an object")
    different = set(definition["required"]) ^ obj.keys()
    if different:
        raise ValueError(f"{where}: missing or unexpected fields: {sorted(different)}")
    for key, value in obj.items():
        if key in nested:
            continue
        if (not isinstance(value, str) or not value.strip() or value.strip() != value
                or not value.isprintable()):
            raise ValueError(f"{where}.{key}: expected non-empty, trimmed text")


def keys(values, allowed, where):
    if not isinstance(values, list) or not values:
        raise ValueError(f"{where}: expected a non-empty list")
    for key in values:
        if not isinstance(key, str) or key not in allowed:
            raise ValueError(f"{where}: unknown key {key!r}")
    if len(values) != len(set(values)):
        raise ValueError(f"{where}: repeated key")


def check_url(value, sid):
    """Only the shape of a public HTTPS link is checkable offline."""
    try:
        url = urlsplit(value)
        # urlsplit alone accepts invalid ports. Accessing .port checks syntax and range.
        port = url.port
    except ValueError as exc:
        raise ValueError(f"{sid}: invalid HTTPS URL") from exc
    host = url.hostname or ""
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if (not value.startswith("https://") or url.username is not None or port == 0
            or url.netloc.endswith(":") or len(host) > 253
            or not re.fullmatch(rf"(?:{label}\.)+{label}", host)
            or re.search(r'[\s\\<>"{}|^]|%(?![0-9a-fA-F]{2})', value)):
        raise ValueError(f"{sid}: invalid HTTPS URL")


def check_period(text, published_year, where):
    # In catalog prose, group thousands with a space to distinguish counts from years.
    for start, end in re.findall(r"\b(19[0-9]{2}|2[0-9]{3})(?:/([0-9]{2}))?\b", text):
        year = int(start)
        if end and int(end) == (year + 1) % 100:  # e.g. the 2018/19 survey
            year += 1
        if year > published_year:
            raise ValueError(f"{where}: year {year} after publication in {published_year}")


def check_sources(sources, cities, defs):
    if not isinstance(sources, list) or not sources:
        raise ValueError("sources.json: expected a non-empty array")
    indexed = {}
    citations = set()
    for i, source in enumerate(sources, 1):
        where = f"sources.json #{i}"
        record(source, where, defs["source"], ("cities", "evidence"))
        sid = source["id"]
        if not re.fullmatch(defs["slug"]["pattern"], sid) or sid in indexed:
            raise ValueError(f"{where}: invalid or duplicate source id {sid!r}")
        keys(source["cities"], cities, f"{sid}.cities")
        check_url(source["url"], sid)
        published = source["published"]
        if not re.fullmatch(defs["source"]["properties"]["published"]["pattern"], published):
            raise ValueError(f"{sid}: expected YYYY-MM or YYYY-MM-DD")
        try:
            stamp = date.fromisoformat(published + ("-01" if len(published) == 7 else ""))
        except ValueError as exc:
            raise ValueError(f"{sid}: invalid publication date") from exc
        if stamp.year < 1900 or stamp > date.today():
            raise ValueError(f"{sid}: publication date out of range")
        # No in-year lookahead, even if only the publication month is known.
        indexed[sid] = (stamp.year + 1, source["cities"])
        evidence = source["evidence"]
        if not isinstance(evidence, dict) or not evidence:
            raise ValueError(f"{sid}: missing evidence")
        for need_id, citation in evidence.items():
            record(citation, f"{sid}.{need_id}", defs["citation"])
            check_period(citation["fact"], stamp.year, f"{sid}.{need_id}.fact")
            citations.add((sid, need_id))
    return indexed, citations


def check_distinct(seen, value, field, where):
    words = re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold().replace("ё", "е"))
    if not words:
        raise ValueError(f"{where}: empty {field}")
    phrase, tokens = " ".join(words), set(words)
    compact = "".join(words)  # initiatives::norm ignores spaces too.
    for other, old, old_tokens in seen:
        overlap = len(tokens & old_tokens) / len(tokens | old_tokens)
        # SequenceMatcher can depend on argument order. Use a stable orientation.
        matcher = SequenceMatcher(None, *sorted((old, phrase)), autojunk=False)
        if (old.replace(" ", "") == compact or overlap >= 0.8
                or (matcher.quick_ratio() >= 0.88 and matcher.ratio() >= 0.88)):
            raise ValueError(f"{where}: duplicate or near-duplicate {field} of {other}")
    seen.append((where, phrase, tokens))


def validate(directory):
    defs = decode((directory / "schema.json").read_text("utf-8"), "schema.json")["$defs"]
    for name in ("need", "game", "source", "citation"):
        if set(defs[name]["required"]) != set(defs[name]["properties"]):
            raise ValueError(f"schema.json: {name} must require all its properties")
    cities, skills = engine_keys()
    sources = decode((directory / "sources.json").read_text("utf-8"), "sources.json")
    indexed, unused = check_sources(sources, cities, defs)
    topics = defs["need"]["properties"]["topic"]["enum"]
    seen = {"problem": [], "signal": []}
    rows = {}
    # Split only physical lines: str.splitlines() also treats VT and U+2028 as delimiters.
    text = (directory / "needs.jsonl").read_text("utf-8")
    for line_no, line in enumerate(text.removesuffix("\n").split("\n"), 1):
        where = f"needs.jsonl:{line_no}"
        need = decode(line, where)
        record(need, where, defs["need"], ("available_year", "game"))
        item, city, sid = need["id"], need["city"], need["source_id"]
        where += f" ({item})"
        if item in rows or not re.fullmatch(defs["id"]["pattern"], item):
            raise ValueError(f"{where}: invalid or duplicate id")
        if city not in cities or not item.startswith(city + "."):
            raise ValueError(f"{where}: invalid city or city prefix")
        if need["topic"] not in topics:
            raise ValueError(f"{where}: unknown topic")
        if sid not in indexed or (sid, item) not in unused:
            raise ValueError(f"{where}: missing source or evidence in {sid}")
        available, covered = indexed[sid]
        if city not in covered:
            raise ValueError(f"{where}: source {sid} does not cover {city}")
        if type(need["available_year"]) is not int or need["available_year"] != available:
            raise ValueError(f"{where}: available_year must be {available} for {sid}")
        unused.remove((sid, item))
        game = need["game"]
        record(game, where + ".game", defs["game"], ("skills",))
        keys(game["skills"], skills, where + ".game.skills")
        if len(game["skills"]) > 3:
            raise ValueError(f"{where}: more than three skills")
        if len(need["problem"]) > 180 or not re.search("[А-Яа-яЁё]", need["problem"]):
            raise ValueError(f"{where}: expected a Russian problem of at most 180 characters")
        for field in ("signal", "problem", "audience"):
            check_period(need[field], available - 1, f"{where}.{field}")
        for field in ("visible_when", "constraints", "check"):
            check_period(game[field], available - 1, f"{where}.game.{field}")
        for field, history in seen.items():
            check_distinct(history, need[field], field, where)
        rows[item] = need
    if unused:
        raise ValueError(f"sources.json: unreferenced evidence {sorted(unused)[0]}")
    covered = {r["city"] for r in rows.values()}
    themes = {r["topic"] for r in rows.values()}
    if len(rows) < 60 or len(covered) < 5 or not {"kyiv", "warsaw", "berlin"} <= covered:
        raise ValueError("need at least 60 observations in 5 cities including kyiv, berlin and warsaw")
    if len(themes) < 10 or not REQUIRED_TOPICS <= themes:
        raise ValueError(f"need 10 topics, including {sorted(REQUIRED_TOPICS - themes)}")
    return list(rows.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", type=Path, default=CATALOG)
    parser.add_argument("--year", type=int, help="summarize only observations known by this year")
    args = parser.parse_args()
    if args.year is not None and not 1 <= args.year <= 9999:
        parser.error("--year must be between 1 and 9999")
    try:
        rows = validate(args.directory)
    except (OSError, ValueError, KeyError, TypeError, re.error) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if args.year is not None:
        rows = [r for r in rows if r["available_year"] <= args.year]
        print(f"Known by {args.year}: {len(rows)}")
    sources = {r["source_id"] for r in rows}
    print(f"OK: {len(rows)} observations, {len(sources)} sources")
    for field in ("city", "topic", "available_year"):
        counts = Counter(r[field] for r in rows)
        print(field + ":", ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
