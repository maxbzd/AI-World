"""Фикстуры: настоящий мир из Rust-ядра (собирается один раз) и крошечный синтетический мир."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def aiworld_bin(tmp_path_factory) -> Path:
    env = os.environ.get("AIWORLD_BIN")
    if env and Path(env).exists():
        return Path(env)
    target = Path(os.environ.get("AIWORLD_TARGET_DIR") or tmp_path_factory.mktemp("target"))
    exe = target / "release" / "aiworld"
    if not exe.exists():
        if not shutil.which("cargo"):
            pytest.skip("нет cargo и AIWORLD_BIN")
        r = subprocess.run(["cargo", "build", "--release", "-p", "aiworld-core"], cwd=REPO,
                           env={**os.environ, "CARGO_TARGET_DIR": str(target)}, capture_output=True, text=True)
        if r.returncode != 0:
            pytest.skip(f"ядро не собралось: {r.stderr[-300:]}")
    return exe


def _run(exe, *args):
    r = subprocess.run([str(exe), *args], cwd=REPO, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-500:]
    return r.stdout


@pytest.fixture(scope="session")
def worlds(aiworld_bin, tmp_path_factory):
    """base (3 мес.) и 4 пересеянных форка до 8 мес.; общая история до форка."""
    d = tmp_path_factory.mktemp("worlds")
    base = d / "base.db"
    _run(aiworld_bin, "new", "--db", str(base), "--seed", "1", "--residents", "40")
    _run(aiworld_bin, "run", "--db", str(base), "--months", "3")
    forks = []
    for k in range(1, 5):
        f = d / f"fork{k}.db"
        _run(aiworld_bin, "fork", "--db", str(base), "--out", str(f), "--reseed", str(100 + k))
        _run(aiworld_bin, "run", "--db", str(f), "--months", "5")
        forks.append(f)
    return {"dir": d, "base": base, "forks": forks, "bin": aiworld_bin}


@pytest.fixture()
def tiny_world(tmp_path) -> Path:
    """Руками собранный мир: два жителя, известные деньги и настроение (проверка свёртки без ядра)."""
    p = tmp_path / "tiny.db"
    con = sqlite3.connect(p)
    con.executescript("""CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE events (seq INTEGER PRIMARY KEY AUTOINCREMENT, t INTEGER NOT NULL, kind TEXT NOT NULL, subject INTEGER, payload TEXT NOT NULL);
        CREATE TABLE llm_calls (key TEXT PRIMARY KEY, kind TEXT NOT NULL, model TEXT NOT NULL, request TEXT NOT NULL, response TEXT NOT NULL);""")
    tr = dict(openness=.5, conscientiousness=.5, extraversion=.5, agreeableness=.5, neuroticism=.5)
    body = dict(health=80.0, energy=70.0, fitness=50.0, appearance=50.0, mood=60.0)

    def born(i, cash):
        return (0, "born", i, dict(type="born", id=i, name=f"P{i}", sex="male", born=-10_000_000, traits=tr, body=body, skill=40.0,
                                    district="Podil", profession="teacher", wage_minor=1_000_000, cash_minor=cash, owns_home=False, lifestyle="standard"))

    price = dict(category="smartphone", tier="standard", minor=500_000, provenance="placeholder", confidence=0.1)
    ev = [
        born(0, 100_000), born(1, 200_000),
        (100, "payday", 0, dict(type="payday", id=0, amount_minor=1_000_000)),
        (200, "living_costs", 0, dict(type="living_costs", id=0, amount_minor=300_000, housing_minor=200_000, food_minor=100_000, provenance="placeholder")),
        (300, "action_resolved", 0, dict(type="action_resolved", id=0, intent="buy phone", actions=[dict(
            primitive=dict(kind="buy", category="smartphone", tier="standard"), ok=True, note="bought", minutes=30, price=price,
            effects=[[0, dict(type="cash", amount=-500_000)], [0, dict(type="stat", stat="mood", d=50.0)]])])),
        (400, "action_resolved", 0, dict(type="action_resolved", id=0, intent="give", actions=[dict(
            primitive=dict(kind="transfer", to=1, amount_minor=100_000), ok=True, note="gave", minutes=5, price=None,
            effects=[[0, dict(type="cash", amount=-100_000)], [1, dict(type="cash", amount=100_000)], [1, dict(type="relation", **{"with": 0}, d=0.3)]])])),
        (500, "effects", 1, dict(type="effects", id=1, cause="drift", effects=[[1, dict(type="stat", stat="mood", d=-100.0)]])),
        (600, "died", 1, dict(type="died", id=1, cause="test")),
    ]
    for t, k, s, pl in ev:
        con.execute("INSERT INTO events (t,kind,subject,payload) VALUES (?,?,?,?)", (t, k, s, json.dumps(pl)))
    con.execute("INSERT INTO meta VALUES ('now','700')")
    con.execute("INSERT INTO llm_calls VALUES ('a','reflect','mock','{}','{\"thought\":\"x\"}'), ('b','reflect','mock','{}','not json'), ('c','social','mock','{}','{\"error\":\"boom\"}')")
    con.commit()
    con.close()
    return p
