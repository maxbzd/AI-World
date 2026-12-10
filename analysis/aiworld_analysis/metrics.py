"""Метрики мира: богатство, долги, смерти, покупки, социальный граф, вызовы моделей, происхождение чисел."""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from .loader import World, sim_time_to_ts, ts_to_sim_time

PLACEHOLDER_WARN_SHARE = 0.5


def gini(values) -> float:
    """Коэффициент Джини. Для сумм с долгами (отрицательные значения) формула остаётся прежней
    и может выйти за [0,1]; если сумма <= 0, возвращается NaN."""
    x = np.sort(np.asarray(values, dtype=float))
    n = len(x)
    if n == 0 or x.sum() <= 0:
        return float("nan")
    i = np.arange(1, n + 1)
    return float(((2 * i - n - 1) * x).sum() / (n * x.sum()))


def month_grid(world: World, freq: str = "MS") -> pd.DatetimeIndex:
    """Даты среза: начало каждого периода от старта до конца мира (последняя точка = конец мира)."""
    start = world.events["date"].min().normalize()
    end = world.end_date
    g = pd.date_range(start, end, freq=freq)
    if len(g) == 0:
        return pd.DatetimeIndex([end])
    if end - g[-1] < pd.Timedelta(days=1):
        g = g[:-1].append(pd.DatetimeIndex([end]))
    elif g[-1] < end:
        g = g.append(pd.DatetimeIndex([end]))
    return g


def wealth_wide(world: World, freq: str = "MS", alive_only: bool = True) -> pd.DataFrame:
    """Деньги (грн) жителей на сетке дат: строки = даты, столбцы = id. Умершие -> NaN, если alive_only."""
    grid = month_grid(world, freq)
    w = world.wealth.sort_values("seq").copy()
    w["date"] = sim_time_to_ts(w["t"])
    ids = sorted(w["id"].unique())
    piv = w.pivot_table(index="date", columns="id", values="cash_minor", aggfunc="last").reindex(columns=ids)
    allidx = piv.index.union(grid)
    wide = piv.reindex(allidx).ffill().reindex(grid) / 100.0
    if alive_only:
        died = world.residents.set_index("id")["died_t"].dropna()
        for rid, dt in died.items():
            wide.loc[wide.index >= sim_time_to_ts(dt), rid] = np.nan
    return wide


def wealth_percentiles(world: World, freq: str = "MS", qs=(0.1, 0.25, 0.5, 0.75, 0.9)) -> pd.DataFrame:
    """Перцентили денег (грн) среди живых по датам; плюс mean, gini, share_in_debt, n_alive."""
    wide = wealth_wide(world, freq)
    out = wide.quantile(list(qs), axis=1).T
    out.columns = [f"p{int(q * 100)}" for q in qs]
    out["mean"] = wide.mean(axis=1)
    out["gini"] = wide.apply(lambda r: gini(r.dropna().values), axis=1)
    out["share_in_debt"] = (wide < 0).sum(axis=1) / wide.notna().sum(axis=1).replace(0, np.nan)
    out["n_alive"] = wide.notna().sum(axis=1)
    return out


def mood_series(world: World, freq: str = "MS") -> pd.DataFrame:
    """Настроение живых по датам: mean, p10, p50, p90."""
    grid = month_grid(world, freq)
    b = world.body.sort_values("seq").copy()
    b["date"] = sim_time_to_ts(b["t"])
    piv = b.pivot_table(index="date", columns="id", values="mood", aggfunc="last")
    wide = piv.reindex(piv.index.union(grid)).ffill().reindex(grid)
    died = world.residents.set_index("id")["died_t"].dropna()
    for rid, dt in died.items():
        if rid in wide:
            wide.loc[wide.index >= sim_time_to_ts(dt), rid] = np.nan
    return pd.DataFrame({"mean": wide.mean(axis=1), "p10": wide.quantile(0.1, axis=1),
                         "p50": wide.median(axis=1), "p90": wide.quantile(0.9, axis=1)})


def deaths(world: World) -> pd.DataFrame:
    r = world.residents
    d = r[~r["alive"]].copy()
    if len(d) == 0:
        return pd.DataFrame(columns=["id", "name", "died_date", "age", "cause"])
    d["died_date"] = sim_time_to_ts(d["died_t"].astype(float))
    d["age"] = (d["died_t"].astype(float) - d["born_t"]) / (365.25 * 1440)
    return d[["id", "name", "died_date", "age", "death_cause"]].rename(columns={"death_cause": "cause"})


def distress(world: World, freq: str = "MS") -> pd.DataFrame:
    """Сколько раз и скольких жителей настиг финансовый кризис по периодам."""
    e = world.events[world.events["kind"] == "distress"]
    if e.empty:
        return pd.DataFrame(columns=["events", "residents"])
    g = e.groupby(pd.Grouper(key="date", freq=freq))
    return pd.DataFrame({"events": g.size(), "residents": g["subject"].nunique()})


def purchases_by_category(world: World) -> pd.DataFrame:
    """Состоявшиеся покупки: число и сумма (грн) по категории и происхождению цены."""
    a = world.actions
    b = a[(a["kind"] == "buy") & a["ok"]].copy()
    if b.empty:
        return pd.DataFrame(columns=["category", "provenance", "n", "spent_uah"])
    b["spent_minor"] = b["price_minor"].fillna(-b["cash_delta_minor"])
    g = b.groupby(["category", "provenance"], dropna=False).agg(n=("seq", "size"), spent_minor=("spent_minor", "sum")).reset_index()
    g["spent_uah"] = g["spent_minor"] / 100.0
    return g.drop(columns="spent_minor").sort_values("spent_uah", ascending=False).reset_index(drop=True)


def provenance_share(world: World) -> pd.DataFrame:
    """Происхождение всех цен в журнале: действия с ценой (по числу и сумме) и расходы на жизнь."""
    rows = []
    a = world.actions
    p = a[a["price_minor"].notna()]
    for prov, g in p.groupby("provenance"):
        rows.append({"source": "action_price", "provenance": prov, "n": len(g), "amount_uah": g["price_minor"].sum() / 100.0})
    lc = world.events[world.events["kind"] == "living_costs"]
    if len(lc):
        for prov, g in lc.groupby("provenance"):
            rows.append({"source": "living_costs", "provenance": prov, "n": len(g), "amount_uah": g["amount_minor"].sum() / 100.0})
    df = pd.DataFrame(rows, columns=["source", "provenance", "n", "amount_uah"])
    return df


def placeholder_share(world: World) -> dict:
    """Доля заглушек среди цен журнала (по сумме денег и по числу записей)."""
    df = provenance_share(world)
    if df.empty:
        return {"share_amount": float("nan"), "share_n": float("nan"), "dominant": False, "total_n": 0}
    ph = df[df["provenance"] == "placeholder"]
    sa = ph["amount_uah"].sum() / df["amount_uah"].sum() if df["amount_uah"].sum() else float("nan")
    sn = ph["n"].sum() / df["n"].sum()
    return {"share_amount": float(sa), "share_n": float(sn), "total_n": int(df["n"].sum()),
            "dominant": bool(sa > PLACEHOLDER_WARN_SHARE or sn > PLACEHOLDER_WARN_SHARE)}


def pack_provenance(pack_dir) -> dict:
    """Происхождение записей пака (цены и зарплаты) читается прямо из TOML. {} если пака нет."""
    import tomllib
    pack_dir = Path(pack_dir)
    out: dict = {}
    for fname, key in (("catalog.toml", "item"), ("professions.toml", "profession")):
        f = pack_dir / fname
        if not f.exists():
            return {}
        data = tomllib.loads(f.read_text())
        cnt: dict[str, int] = {}
        for it in data.get(key, []):
            p = it.get("provenance", "placeholder")
            cnt[p] = cnt.get(p, 0) + 1
        out["prices" if key == "item" else "wages"] = cnt
    return out


def find_pack(world: World, hint=None) -> Path | None:
    cands = []
    if hint:
        cands.append(Path(hint))
    name = world.events["pack"].dropna().iloc[0] if "pack" in world.events and world.events["pack"].notna().any() else "kyiv-2019"
    here = Path(__file__).resolve()
    for base in (Path.cwd(), here.parents[2]):
        cands.append(base / "data" / "world" / name)
    for c in cands:
        if (c / "catalog.toml").exists():
            return c
    return None


def social_edges(world: World) -> pd.DataFrame:
    """Итоговый граф отношений (направленный): src, dst, weight, n_updates."""
    r = world.fold.relations
    if r.empty:
        return pd.DataFrame(columns=["src", "dst", "weight", "n_updates"])
    g = r.sort_values("seq").groupby(["src", "dst"])
    return pd.DataFrame({"weight": g["weight"].last(), "n_updates": g.size()}).reset_index()


def relation_timeline(world: World, freq: str = "MS") -> pd.DataFrame:
    """Сумма положительных и отрицательных дельт отношений по периодам и число связей."""
    r = world.fold.relations.copy()
    if r.empty:
        return pd.DataFrame(columns=["pos", "neg", "n"])
    r["date"] = sim_time_to_ts(r["t"])
    g = r.groupby(pd.Grouper(key="date", freq=freq))
    return pd.DataFrame({"pos": g["d"].apply(lambda s: s[s > 0].sum()), "neg": g["d"].apply(lambda s: s[s < 0].sum()), "n": g.size()})


def meetings(world: World) -> pd.DataFrame:
    """Кто с кем встречался: пары (a<b) с числом реплик (say) и отношенческих дельт между ними."""
    a = world.actions
    say = a[(a["kind"] == "say") & a["to"].notna()]
    rows: dict[tuple[int, int], dict] = {}
    for rid, to in zip(say["id"], say["to"]):
        k = tuple(sorted((int(rid), int(to))))
        rows.setdefault(k, {"say": 0, "rel_updates": 0})["say"] += 1
    for s, d in zip(world.fold.relations["src"], world.fold.relations["dst"]):
        k = tuple(sorted((int(s), int(d))))
        rows.setdefault(k, {"say": 0, "rel_updates": 0})["rel_updates"] += 1
    df = pd.DataFrame([{"a": k[0], "b": k[1], **v} for k, v in rows.items()], columns=["a", "b", "say", "rel_updates"])
    return df.sort_values(["say", "rel_updates"], ascending=False).reset_index(drop=True)


def social_summary(world: World) -> dict:
    e = social_edges(world)
    m = meetings(world)
    if e.empty:
        return {"edges": 0, "pairs_met": len(m), "mean_weight": float("nan"), "negative_edges": 0, "top_connected": []}
    deg = pd.concat([e["src"], e["dst"]]).value_counts().head(3)
    return {"edges": len(e), "pairs_met": len(m), "mean_weight": float(e["weight"].mean()),
            "negative_edges": int((e["weight"] < 0).sum()), "top_connected": [(int(i), int(n)) for i, n in deg.items()]}


_ERR = re.compile(r"\b(error|invalid|failed|parse)\b", re.I)


def _is_failure(resp: str) -> bool:
    if resp is None or not resp.strip():
        return True
    try:
        j = json.loads(resp)
    except Exception:
        return True
    if isinstance(j, dict):
        for k in ("error", "parse_error", "failure"):
            if j.get(k):
                return True
    return False


def llm_stats(world: World) -> pd.DataFrame:
    """Вызовы моделей: число, средняя длина запроса и ответа, число сбоев разбора по (kind, model)."""
    c = world.llm_calls
    if c.empty:
        return pd.DataFrame(columns=["kind", "model", "calls", "avg_request_chars", "avg_response_chars", "parse_failures"])
    c = c.assign(req_len=c["request"].str.len(), resp_len=c["response"].str.len(), fail=c["response"].map(_is_failure))
    g = c.groupby(["kind", "model"])
    return g.agg(calls=("key", "size"), avg_request_chars=("req_len", "mean"), avg_response_chars=("resp_len", "mean"),
                 parse_failures=("fail", "sum")).reset_index()


def event_mix(world: World, freq: str = "MS") -> pd.DataFrame:
    e = world.events
    return e.groupby([pd.Grouper(key="date", freq=freq), "kind"]).size().unstack(fill_value=0)


def cashflow_by_source(world: World) -> pd.DataFrame:
    cf = world.fold.cashflow
    if cf.empty:
        return pd.DataFrame(columns=["source", "n", "total_uah"])
    g = cf.groupby("source")["amount_minor"].agg(["size", "sum"])
    g.columns = ["n", "total_minor"]
    g["total_uah"] = g["total_minor"] / 100.0
    return g.drop(columns="total_minor").sort_values("total_uah").reset_index()


def summarize(world: World, pack=None) -> str:
    """Текстовая сводка для CLI."""
    L: list[str] = []
    e = world.events
    snap = world.snapshot()
    alive = snap[snap["alive"]]
    L.append(f"Мир: {world.path.name}   {e['date'].min().date()} -> {world.end_date.date()}   событий: {len(e)}")
    wc = e[e["kind"] == "world_created"]
    if len(wc):
        p = wc.iloc[0]["payload"]
        L.append(f"Создан: зерно {p['seed']}, жителей {p['residents']}, пак {p['pack']}")
    rs = e[e["kind"] == "reseeded"]
    if len(rs):
        L.append("Пересев зерна (форк): " + ", ".join(f"seq {s} -> зерно {int(sd)}" for s, sd in zip(rs["seq"], rs["seed"])))
    L.append(f"Жителей: {len(snap)}, живых: {len(alive)}, умерших: {len(snap) - len(alive)}")
    L.append("\nСобытия по видам:")
    for k, n in e["kind"].value_counts().items():
        L.append(f"  {k:<16}{n}")
    if len(alive):
        c = alive["cash_uah"]
        L.append(f"\nДеньги живых (грн): p10 {c.quantile(.1):,.0f}  медиана {c.median():,.0f}  p90 {c.quantile(.9):,.0f}  "
                 f"среднее {c.mean():,.0f}")
        L.append(f"Джини: {gini(c.values):.3f}   доля в долгах: {(c < 0).mean():.1%}   настроение (среднее): {alive['mood'].mean():.1f}")
    ds = distress(world, "YS")
    L.append(f"Финансовых кризисов: {int(e['kind'].eq('distress').sum())} (жителей затронуто: {e.loc[e['kind'] == 'distress', 'subject'].nunique()})")
    d = deaths(world)
    if len(d):
        L.append("Смерти: " + "; ".join(f"#{r.id} {r.name} ({r.age:.0f} л., {r.cause})" for r in d.itertuples()))
    else:
        L.append("Смертей нет")
    pur = purchases_by_category(world)
    if len(pur):
        L.append("\nПокупки по категориям (топ-8 по сумме):")
        t = pur.groupby("category").agg(n=("n", "sum"), spent_uah=("spent_uah", "sum")).sort_values("spent_uah", ascending=False).head(8)
        for cat, r in t.iterrows():
            L.append(f"  {str(cat):<26}{int(r.n):>6} шт.  {r.spent_uah:>12,.0f} грн")
    a = world.actions
    if len(a):
        L.append(f"\nДействий: {len(a)}, выполнено {a['ok'].mean():.1%}; по видам: " + ", ".join(f"{k} {n}" for k, n in a["kind"].value_counts().items()))
    ss = social_summary(world)
    L.append(f"\nСоциальный граф: связей {ss['edges']}, пар с контактом {ss['pairs_met']}, средний вес {ss['mean_weight']:.3f}, "
             f"отрицательных {ss['negative_edges']}")
    ls = llm_stats(world)
    if len(ls):
        L.append("\nВызовы моделей (kind, model: число, ср. запрос/ответ в символах, сбои разбора):")
        for r in ls.itertuples():
            L.append(f"  {r.kind:<10}{r.model:<12}{r.calls:>6}  {r.avg_request_chars:>8.0f} / {r.avg_response_chars:<6.0f} сбоев {r.parse_failures}")
    else:
        L.append("\nВызовов моделей в кэше нет")
    # происхождение чисел
    L.append("\nПроисхождение чисел (provenance):")
    ps = provenance_share(world)
    if ps.empty:
        L.append("  цен в журнале нет")
    else:
        for r in ps.itertuples():
            L.append(f"  {r.source:<14}{r.provenance:<14}{r.n:>7} записей  {r.amount_uah:>14,.0f} грн")
    sh = placeholder_share(world)
    pk = find_pack(world, pack)
    pkp = pack_provenance(pk) if pk else {}
    if pkp:
        L.append(f"  пак {pk.name}: цены {pkp.get('prices')}, зарплаты {pkp.get('wages')}")
    wage_ph = pkp.get("wages", {}).get("placeholder", 0) > 0 and sum(v for k, v in pkp.get("wages", {}).items() if k != "placeholder") == 0
    if sh["dominant"] or wage_ph:
        L.append(f"  ВНИМАНИЕ: заглушки (placeholder) преобладают: {sh['share_amount']:.0%} суммы и {sh['share_n']:.0%} записей с ценой"
                 + ("; все зарплаты пака тоже заглушки" if wage_ph else "") + ".")
        L.append("  Выводы про деньги (долги, Джини, богатство) НЕ говорят о реальности, только о движке.")
    return "\n".join(L)
