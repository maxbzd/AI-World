import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from price_check import Z99, band, check_proposed


def test_median_accepted_z_zero():
    v = check_proposed("haircut", "standard", 300, 300, 0.3)
    assert v.accepted and abs(v.z) < 1e-12


def test_ten_times_rejected():
    v = check_proposed("haircut", "standard", 3000, 300, 0.3)
    assert not v.accepted and v.z > Z99


def test_nonpositive_rejected():
    assert not check_proposed("x", "y", 0, 100, 0.2).accepted
    assert not check_proposed("x", "y", -5, 100, 0.2).accepted


def test_band_edges_match_guard():
    lo, hi = band(300, 0.3, 1.2, 1.1)
    assert check_proposed("h", "s", lo * 1.001, 300, 0.3, 1.2, 1.1).accepted
    assert check_proposed("h", "s", hi * 1.001, 300, 0.3, 1.2, 1.1).accepted is False
    assert check_proposed("h", "s", lo * 0.999, 300, 0.3, 1.2, 1.1).accepted is False
    assert math.isclose(hi / lo, math.exp(2 * Z99 * 0.3))


def test_district_and_inflation_shift_expected():
    v = check_proposed("h", "s", 300 * 1.2 * 1.1, 300, 0.3, 1.2, 1.1)
    assert v.accepted and abs(v.z) < 1e-9
