"""Run from a clean checkout using Python 3.11+ standard library only."""
import sys
import unittest

sys.dont_write_bytecode = True

import checks
from collect import HERE
from metrics import as_json


def main():
    if not __debug__:
        raise SystemExit("Запустите без -O")
    suite = unittest.defaultTestLoader.loadTestsFromModule(checks)
    result = unittest.TextTestRunner().run(suite)
    if not result.wasSuccessful():
        raise SystemExit(1)
    generated = as_json()
    if generated != (HERE / "metrics.json").read_text(encoding="utf-8"):
        raise SystemExit("Результаты изменились: сравните вывод python3 metrics.py и metrics.json")
    print("№37: 93 пары + 8 повторов, имитатор отдельно, заново рассчитанные метрики совпали.")


if __name__ == "__main__":
    main()
