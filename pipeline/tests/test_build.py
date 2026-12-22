import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_pack
import fetch_nbu
import fetch_overpass
import fetch_worldbank
import fetch_wikidata


def test_inflation_base_is_one_and_monotonic():
    cpi = {"2018": 100.0, "2019": 110.0, "2020": 121.0, "2021": 133.1, "2022": 146.41}
    a = build_pack.inflation_anchors(cpi)
    assert a[2019] == 1.0
    assert math.isclose(a[2020], 1.1, rel_tol=1e-9)  # 10% в год -> ровно 1.1 в геом. среднем
    assert a[2019] < a[2020] < a[2021] < a[2022]


def test_district_weights_mean_one():
    w = build_pack.district_weights({"a": 100.0, "b": 300.0})
    assert w == {"a": 0.5, "b": 1.5}


def test_wb_parse_skips_null():
    txt = '[{"page":1},[{"date":"2019","value":5.5},{"date":"2020","value":null}]]'
    assert fetch_worldbank.parse(txt) == {"2019": 5.5}


def test_nbu_parse_rate():
    assert fetch_nbu.parse_rate('[{"r030":840,"rate":27.6883,"cc":"USD"}]') == 27.6883
    assert fetch_nbu.parse_rate("[]") is None
    assert len(fetch_nbu.month_starts()) == 48


def test_match_district_uk_and_en():
    assert fetch_overpass.match_district("Солом’янський район") == "solomianskyi"
    assert fetch_overpass.match_district("Pechersk Raion") == "pecherskyi"
    assert fetch_overpass.match_district("Lviv") is None


def test_count_query_has_all_amenities():
    q = fetch_overpass.count_query("rel(1);map_to_area")
    assert q.count("out count;") == len(fetch_overpass.AMENITIES)


def test_pick_latest_population():
    rows = [
        {"dLabel": {"value": "Podilskyi District"}, "d": {"value": "http://x/Q1"}, "pop": {"value": "100"}, "time": {"value": "2015-01-01"}},
        {"dLabel": {"value": "Podilskyi District"}, "d": {"value": "http://x/Q1"}, "pop": {"value": "120"}, "time": {"value": "2020-01-01"}},
    ]
    assert fetch_wikidata.pick_latest(rows)["podilskyi"]["pop"] == 120.0
