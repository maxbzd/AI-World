import re
import subprocess

import pandas as pd

from aiworld_analysis import compare, load_world, metrics, plots
from aiworld_analysis.cli import main


def test_fold_matches_core_report(worlds):
    """Наша свёртка журнала даёт те же число живых, долги и медиану, что `aiworld report` ядра."""
    db = worlds["forks"][0]
    from conftest import REPO  # report читает пак относительно cwd
    out = subprocess.run([str(worlds["bin"]), "report", "--db", str(db)], capture_output=True, text=True, cwd=REPO).stdout
    alive = int(re.search(r"Живых:\s*(\d+)", out).group(1))
    median = float(re.search(r"медиана\s*(-?\d+)", out).group(1))
    debt = int(re.search(r"в долгах\s*(\d+)", out).group(1))
    s = load_world(db).snapshot()
    a = s[s["alive"]]
    assert len(a) == alive
    assert abs(a["cash_uah"].median() - median) <= 1.5
    assert int((a["cash_uah"] < 0).sum()) == debt


def test_summary_and_provenance(worlds, capsys):
    assert main(["summary", str(worlds["forks"][0])]) == 0
    out = capsys.readouterr().out
    assert "Джини" in out and "Происхождение чисел" in out
    assert "ВНИМАНИЕ" in out           # цены пака пока заглушки


def test_tables_nonempty(worlds):
    w = load_world(worlds["forks"][0])
    assert len(w.residents) == 40 and len(w.actions) > 100
    wp = metrics.wealth_percentiles(w)
    assert (wp["p10"] <= wp["p50"]).all() and (wp["p50"] <= wp["p90"]).all()
    assert len(metrics.purchases_by_category(w)) > 0
    assert len(metrics.llm_stats(w)) >= 2


def test_fork_divergence_after_fork_point(worlds):
    base = load_world(worlds["base"])
    a, b = (load_world(p) for p in worlds["forks"][:2])
    d = compare.first_divergence(a, b)
    assert d["relation"] == "diverged"
    assert d["t"] >= base.end_t - 1            # история общая до форка
    assert d["common_events"] >= len(base.events)
    assert compare.first_divergence(base, a)["relation"] == "prefix"


def test_identical_fork_without_reseed(worlds):
    import subprocess
    from conftest import REPO
    f = worlds["dir"] / "same.db"
    subprocess.run([str(worlds["bin"]), "fork", "--db", str(worlds["base"]), "--out", str(f)], cwd=REPO, check=True, capture_output=True)
    subprocess.run([str(worlds["bin"]), "run", "--db", str(f), "--months", "1"], cwd=REPO, check=True, capture_output=True)
    base = load_world(worlds["base"])
    g = load_world(f)
    assert compare.first_divergence(base, g)["relation"] == "prefix"


def test_fates_and_luck(worlds):
    ws = compare.collect_worlds(worlds["forks"])
    d = compare.fate_differences(ws)
    assert len(d) == 40 and d["cash_spread"].max() > 0
    lc = compare.luck_vs_character(ws)
    assert {"cash_uah", "mood"} <= set(lc.index)
    for col in ("luck_share", "persistent_share", "traits_share"):
        assert ((lc[col] >= 0) & (lc[col] <= 1)).all()
    assert (lc["luck_share"] + lc["persistent_share"]).round(9).eq(1).all()
    assert "Сравнение 4 миров" in compare.compare_report(ws)


def test_plots(worlds, tmp_path):
    files = plots.make_plots(load_world(worlds["forks"][0]), tmp_path)
    assert len(files) == 4
    for f in files:
        assert f.exists() and f.stat().st_size > 5_000
        assert f.read_bytes()[:4] == b"\x89PNG"


def test_cli_compare_and_forks(worlds, capsys):
    assert main(["compare", str(worlds["forks"][0]), str(worlds["forks"][1])]) == 0
    assert "Где разошлись" in capsys.readouterr().out
    assert main(["forks", str(worlds["dir"])]) == 0
    assert "Удача против характера" in capsys.readouterr().out
