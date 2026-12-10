import math

from aiworld_analysis import load_world, metrics


def test_cash_fold_on_tiny_world(tiny_world):
    w = load_world(tiny_world)
    s = w.snapshot()
    assert s.loc[0, "cash_minor"] == 100_000 + 1_000_000 - 300_000 - 500_000 - 100_000
    assert s.loc[1, "cash_minor"] == 200_000 + 100_000


def test_mood_clamped_and_death(tiny_world):
    w = load_world(tiny_world)
    s = w.snapshot()
    assert s.loc[0, "mood"] == 100.0       # 60 + 50, зажато
    assert s.loc[1, "mood"] == 0.0         # 60 - 100, зажато
    assert bool(s.loc[0, "alive"]) and not bool(s.loc[1, "alive"])
    d = metrics.deaths(w)
    assert list(d["id"]) == [1] and d.iloc[0]["cause"] == "test"


def test_snapshot_at_earlier_date(tiny_world):
    w = load_world(tiny_world)
    s = w.snapshot(250)          # после зарплаты и расходов, до покупки
    assert s.loc[0, "cash_minor"] == 100_000 + 1_000_000 - 300_000
    assert s.loc[0, "mood"] == 60.0


def test_actions_table(tiny_world):
    a = load_world(tiny_world).actions
    assert list(a["kind"]) == ["buy", "transfer"]
    buy = a.iloc[0]
    assert buy["price_minor"] == 500_000 and buy["provenance"] == "placeholder" and buy["cash_delta_minor"] == -500_000
    assert a.iloc[1]["to"] == 1


def test_relations_and_social(tiny_world):
    w = load_world(tiny_world)
    e = metrics.social_edges(w)
    assert len(e) == 1 and e.iloc[0]["src"] == 1 and e.iloc[0]["dst"] == 0 and math.isclose(e.iloc[0]["weight"], 0.3)


def test_placeholder_warning(tiny_world):
    w = load_world(tiny_world)
    sh = metrics.placeholder_share(w)
    assert sh["dominant"] and sh["share_n"] == 1.0
    assert "ВНИМАНИЕ" in metrics.summarize(w)


def test_llm_stats_detects_failures(tiny_world):
    st = metrics.llm_stats(load_world(tiny_world)).set_index("kind")
    assert st.loc["reflect", "calls"] == 2 and st.loc["reflect", "parse_failures"] == 1
    assert st.loc["social", "parse_failures"] == 1


def test_gini():
    assert metrics.gini([1, 1, 1, 1]) == 0
    assert abs(metrics.gini([0, 0, 0, 10]) - 0.75) < 1e-9
    assert math.isnan(metrics.gini([]))
