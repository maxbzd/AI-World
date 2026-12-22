"""Защита предложенной цены (зеркало core/src/pricing.rs: Pack::check_proposed).

Модель может предложить цену для товара вне каталога; принимается только внутри коридора 1..99 перцентиля
лог-нормального распределения: |ln(p / expected) / sigma| <= Z99 (2.326), expected = median * district_index * inflation.
Все цены в UAH (мажорные единицы); ядро считает в копейках - отношение то же.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

Z99 = 2.326  # core/src/pricing.rs: const Z99


@dataclass(frozen=True)
class Verdict:
    accepted: bool
    z: float | None
    expected: float
    reason: str


def expected_price(median: float, district_index: float = 1.0, inflation: float = 1.0) -> float:
    return median * district_index * inflation


def check_proposed(category: str, tier: str, proposed_uah: float, median: float, sigma: float,
                   district_index: float = 1.0, inflation: float = 1.0) -> Verdict:
    """accept/reject с z-оценкой. sigma - лог-нормальный разброс из каталога."""
    expected = expected_price(median, district_index, inflation)
    if not (proposed_uah > 0) or math.isnan(proposed_uah):
        return Verdict(False, None, expected, "price must be positive")
    if sigma <= 0 or expected <= 0:
        raise ValueError("sigma and expected price must be positive")
    z = math.log(proposed_uah / expected) / sigma
    if abs(z) > Z99:
        return Verdict(False, z, expected,
                       f"proposed price {proposed_uah:.2f} is {z:+.1f} sigma from the expected {expected:.2f} for {category}/{tier}")
    return Verdict(True, z, expected, "ok")


def band(median: float, sigma: float, district_index: float = 1.0, inflation: float = 1.0) -> tuple[float, float]:
    """Допустимый коридор цен (low, high)."""
    e = expected_price(median, district_index, inflation)
    return e * math.exp(-Z99 * sigma), e * math.exp(Z99 * sigma)
