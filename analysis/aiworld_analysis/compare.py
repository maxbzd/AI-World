"""Сравнение форков: где история разошлась, «тот же человек, другая судьба», удача против характера."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .loader import World, load_world, sim_time_to_ts

TRAITS = ["trait_openness", "trait_conscientiousness", "trait_extraversion", "trait_agreeableness", "trait_neuroticism"]
OUTCOMES = {"cash_uah": "деньги, грн", "mood": "настроение", "health": "здоровье", "wage_uah": "зарплата, грн", "alive": "жив (0/1)"}


def _signature(world: World) -> list[tuple]:
    """События без Reseeded: (t, kind, subject, payload) в порядке журнала, вместе с seq."""
    e = world.events
    e = e[e["kind"] != "reseeded"]
    return [(s, t, k, json.dumps(p, sort_keys=True)) for s, t, k, p in zip(e["seq"], e["t"], e["kind"], e["payload"])]


def first_divergence(a: World, b: World) -> dict:
    """Первое событие, в котором два мира расходятся. События `reseeded` (метка форка) пропускаются.

    relation: identical | prefix (один мир продолжение другого) | diverged.
    """
    sa, sb = _signature(a), _signature(b)
    n = min(len(sa), len(sb))
    i = next((i for i in range(n) if sa[i][1:] != sb[i][1:]), None)
    rs = [w.events.loc[w.events["kind"] == "reseeded", "seq"].tolist() for w in (a, b)]
    out = {"a": a.name, "b": b.name, "events_a": len(sa), "events_b": len(sb), "reseeded_seq_a": rs[0], "reseeded_seq_b": rs[1]}
    if i is None:
        out.update(relation="identical" if len(sa) == len(sb) else "prefix", common_events=n, seq_a=None, seq_b=None, t=None, date=None)
        return out
    out.update(relation="diverged", common_events=i, seq_a=sa[i][0], seq_b=sb[i][0], t=sa[i][1], date=sim_time_to_ts(sa[i][1]),
               kind_a=sa[i][2], kind_b=sb[i][2])
    return out


def divergence_matrix(worlds: list[World]) -> pd.DataFrame:
    rows = [first_divergence(a, b) for i, a in enumerate(worlds) for b in worlds[i + 1:]]
    return pd.DataFrame(rows)


def common_date(worlds: list[World]) -> pd.Timestamp:
    """Самая ранняя из дат конца: все миры доходят до неё."""
    return min(w.end_date for w in worlds)


def fates(worlds: list[World], at=None) -> pd.DataFrame:
    """Длинная таблица: по строке на (житель, мир) на дату `at`."""
    at = common_date(worlds) if at is None else pd.Timestamp(at)
    frames = []
    for w in worlds:
        s = w.snapshot(at)
        s = s.assign(world=w.name, wage_uah=s["wage_minor"] / 100.0).reset_index()
        frames.append(s)
    out = pd.concat(frames, ignore_index=True)
    names = worlds[0].residents.set_index("id")["name"]
    out.insert(1, "name", out["id"].map(names))
    out.attrs["at"] = at
    return out


def fate_differences(worlds: list[World], at=None) -> pd.DataFrame:
    """«Тот же человек, другая судьба»: по жителю разброс исходов между мирами (только жители, присутствующие во всех)."""
    f = fates(worlds, at)
    n = len(worlds)
    g = f.groupby("id")
    cnt = g["world"].nunique()
    ids = cnt[cnt == n].index
    f = f[f["id"].isin(ids)]
    g = f.groupby("id")
    out = pd.DataFrame({
        "name": g["name"].first(),
        "cash_min": g["cash_uah"].min(), "cash_max": g["cash_uah"].max(),
        "cash_spread": g["cash_uah"].max() - g["cash_uah"].min(),
        "mood_spread": g["mood"].max() - g["mood"].min(),
        "jobs": g["profession"].apply(lambda s: " | ".join(sorted({str(x) for x in s}))),
        "n_jobs": g["profession"].nunique(dropna=False),
        "alive_all": g["alive"].all(), "alive_any": g["alive"].any(),
    })
    out["fate_differs"] = (out["n_jobs"] > 1) | (out["alive_all"] != out["alive_any"])
    return out.sort_values("cash_spread", ascending=False)


def compare_report(worlds: list[World], at=None, top: int = 8) -> str:
    L: list[str] = []
    at = common_date(worlds) if at is None else pd.Timestamp(at)
    L.append(f"Сравнение {len(worlds)} миров на дату {at.date()}: " + ", ".join(w.name for w in worlds))
    dm = divergence_matrix(worlds)
    L.append("\nГде разошлись истории (первое отличающееся событие, метки reseeded не считаются):")
    if len(dm) > 6:
        dv = dm[dm["relation"] == "diverged"]
        L.append(f"  пар миров: {len(dm)}, разошлись {len(dv)}; первое расхождение: seq {dv['seq_a'].min()} ({dv['date'].min().date()})"
                 f", последнее: seq {dv['seq_a'].max()} ({dv['date'].max().date()}); общих событий от {dm['common_events'].min()}" if len(dv) else
                 f"  пар миров: {len(dm)}, расхождений нет")
    else:
        for r in dm.itertuples():
            if r.relation == "diverged":
                L.append(f"  {r.a} vs {r.b}: seq {r.seq_a}/{r.seq_b}, {r.date.date()}, {r.kind_a} vs {r.kind_b}; общих событий {r.common_events}")
            else:
                L.append(f"  {r.a} vs {r.b}: {r.relation} (общих событий {r.common_events})")
    d = fate_differences(worlds, at)
    L.append(f"\nСудьбы одних и тех же жителей ({len(d)}): разница денег между мирами медиана {d['cash_spread'].median():,.0f} грн, "
             f"макс {d['cash_spread'].max():,.0f} грн; разное настроение медиана {d['mood_spread'].median():.1f}")
    L.append(f"  с разной работой: {int((d['n_jobs'] > 1).sum())}; с разным исходом жив/мёртв: {int((d['alive_all'] != d['alive_any']).sum())}")
    L.append(f"\nСамые разные судьбы (топ-{top} по разбросу денег):")
    for rid, r in d.head(top).iterrows():
        L.append(f"  #{rid} {r['name']}: деньги {r.cash_min:,.0f} .. {r.cash_max:,.0f} грн, настроение ±{r.mood_spread:.1f}, работа: {r.jobs}")
    if len(worlds) >= 3:
        L.append("\nУдача против характера (доли дисперсии исхода между жителями x мирами на эту дату):")
        lc = luck_vs_character(worlds, at)
        L.append(lc.round(3).to_string())
    else:
        L.append("\n(для оценки «удача против характера» нужно >= 3 форков)")
    return "\n".join(L)


def _ols_r2(X: np.ndarray, y: np.ndarray) -> tuple[float, float, np.ndarray]:
    n, p = X.shape
    A = np.column_stack([np.ones(n), X])
    beta, *_ = np.linalg.lstsq(A, y, rcond=None)
    res = y - A @ beta
    ss_tot = ((y - y.mean()) ** 2).sum()
    if ss_tot == 0 or n - p - 1 <= 0:
        return 0.0, 0.0, beta
    r2 = 1 - (res ** 2).sum() / ss_tot
    adj = 1 - (1 - r2) * (n - 1) / (n - p - 1)
    return float(r2), float(max(adj, 0.0)), beta


def luck_vs_character(worlds: list[World], at=None, outcomes=None) -> pd.DataFrame:
    """Разложение дисперсии исхода по K пересеянным форкам (>= 2, лучше >= 5).

    Для жителя i в форке k исход y_ik. Все форки делят прошлое и характер, различается только удача.
    - luck_share: внутрижителевая дисперсия (в среднем по жителям) / полная;
    - persistent_share = 1 - luck_share: устойчивые различия между людьми (с поправкой на шум K форков);
    - traits_share: часть полной дисперсии, объяснённая чертами Big Five (OLS по средним жителя, adj R2);
    - traits_start_share: то же, если добавить стартовые условия (деньги, зарплата, навык, пол).
    """
    at = common_date(worlds) if at is None else pd.Timestamp(at)
    outs = outcomes or list(OUTCOMES)
    f = fates(worlds, at)
    K = len(worlds)
    cnt = f.groupby("id")["world"].nunique()
    f = f[f["id"].isin(cnt[cnt == K].index)]
    res = worlds[0].residents.set_index("id")
    ids = sorted(f["id"].unique())
    Xt = res.loc[ids, TRAITS].to_numpy(float)
    start = pd.DataFrame({
        "cash0": np.log1p(res.loc[ids, "cash0_minor"].clip(lower=0) / 100.0),
        "wage0": np.log1p(res.loc[ids, "wage0_minor"] / 100.0),
        "skill0": res.loc[ids, "skill0"], "male": (res.loc[ids, "sex"] == "male").astype(float)}).to_numpy(float)
    rows = []
    for o in outs:
        piv = f.pivot(index="id", columns="world", values=o).astype(float).loc[ids]
        piv = piv.dropna()
        keep = [i for i in ids if i in piv.index]
        if len(keep) < 8:
            continue
        idx = [ids.index(i) for i in keep]
        within = float(piv.var(axis=1, ddof=1).mean())
        m = piv.mean(axis=1).to_numpy()
        var_m = float(m.var(ddof=1))
        persistent = max(var_m - within / K, 0.0)
        total = persistent + within
        if total == 0:
            continue
        _, adj_t, beta = _ols_r2(Xt[idx], m)
        _, adj_ts, _ = _ols_r2(np.column_stack([Xt[idx], start[idx]]), m)
        tr = min(adj_t * var_m, persistent)
        ts = min(adj_ts * var_m, persistent)
        top = TRAITS[int(np.argmax(np.abs(beta[1:] * Xt[idx].std(axis=0))))].replace("trait_", "")
        rows.append({"outcome": o, "K_forks": K, "n_residents": len(keep), "total_var": total,
                     "luck_share": within / total, "persistent_share": persistent / total,
                     "traits_share": tr / total, "traits_start_share": ts / total, "strongest_trait": top})
    return pd.DataFrame(rows).set_index("outcome") if rows else pd.DataFrame()


def collect_worlds(spec) -> list[World]:
    """Каталог (все *.db) или список путей."""
    if isinstance(spec, (str, Path)):
        spec = [spec]
    paths: list[Path] = []
    for s in spec:
        p = Path(s)
        if p.is_dir():
            paths += sorted(p.glob("*.db"))
        else:
            paths.append(p)
    return [load_world(p) for p in paths]
