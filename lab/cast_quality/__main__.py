"""Из корня проекта: python3 -m lab.cast_quality check"""

import argparse
import json
import sys
import unittest

from .cards import CITIES, COUNTRIES, JOBS, LANGUAGES
from .compare import compare, read_rows, render
from .corpus import cases
from .fixtures import example


def dump(value):
    print(json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True))


def check():
    suite = unittest.defaultTestLoader.loadTestsFromName("lab.cast_quality.test_cast_quality")
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        return 1
    batch = cases()
    clean = {k: example(c) for k, c in batch.items()}
    damaged = {k: example(c, damaged=True) for k, c in batch.items()}
    print("Синтетическая проверка инструмента. A: без подмен. B: с намеренными ошибками.")
    print(*render(compare(batch, clean, damaged), details=False), sep="\n")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Лаборатория качества карточек Founder (офлайн)")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("check", help="регрессии и парная проверка на искусственных ответах")
    sub.add_parser("catalog", help="города, районы и допустимые коды в JSON")
    prompts = sub.add_parser("prompts", help="входы редактора в JSONL без разметки")
    fixtures = sub.add_parser("fixtures", help="искусственная выгрузка JSONL для проверки")
    fixtures.add_argument("kind", choices=("clean", "damaged"))
    pair = sub.add_parser("compare", help="сопоставить полные выгрузки A и B")
    pair.add_argument("a", metavar="A.jsonl")
    pair.add_argument("b", metavar="B.jsonl")
    pair.add_argument("--json", action="store_true", help="весь отчёт в JSON")
    for child in (prompts, fixtures, pair):
        child.add_argument("--split", choices=("all", "dev", "control"), default="all")
    args = parser.parse_args()
    if args.action == "check":
        return check()
    if args.action == "catalog":
        dump({"cities": CITIES, "countries": sorted(COUNTRIES),
              "languages": sorted(LANGUAGES), "professions": sorted(JOBS)})
        return 0
    batch = cases(args.split)
    if args.action == "compare":
        try:
            report = compare(batch, read_rows(args.a, batch), read_rows(args.b, batch))
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        if args.json:
            dump(report)
        else:
            print(*render(report), sep="\n")
    else:
        for case in batch.values():
            dump(case.prompt() if args.action == "prompts" else example(case, args.kind == "damaged"))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
