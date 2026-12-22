"""Загрузка файла мира и свёртка журнала событий в аккуратные таблицы.

Журнал это истина: деньги, настроение и работа жителей восстанавливаются свёрткой событий
ровно так же, как это делает `core/src/world.rs` (без кубиков и цен: события несут дельты).
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any

import pandas as pd

EPOCH = pd.Timestamp("2019-01-01")
STATS = ["health", "energy", "fitness", "appearance", "mood"]


def sim_time_to_ts(t):
    """Минуты с 2019-01-01 -> pandas.Timestamp (работает и для Series/массивов)."""
    return EPOCH + pd.to_timedelta(t, unit="m")


def ts_to_sim_time(date) -> int:
    """'2020-03-01' / Timestamp -> минуты с 2019-01-01."""
    return int((pd.Timestamp(date) - EPOCH) / pd.Timedelta(minutes=1))


def _connect(path: Path) -> sqlite3.Connection:
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        con.execute("SELECT count(*) FROM events").fetchone()
        return con
    except sqlite3.Error:
        return sqlite3.connect(str(path))


def _delta_cash(effects, who):
    return sum(d.get("amount", 0) for rid, d in effects if rid == who and d.get("type") == "cash")


@dataclass
class Fold:
    """Результат свёртки журнала."""
    residents: pd.DataFrame      # по жителю: черты, начальные условия, итоговое состояние
    wealth: pd.DataFrame         # seq,t,id,cash_minor — точка при рождении и при каждом изменении денег
    body: pd.DataFrame           # seq,t,id,health,energy,fitness,appearance,mood,skill
    cashflow: pd.DataFrame       # seq,t,id,amount_minor,source — каждое движение денег
    relations: pd.DataFrame      # seq,t,src,dst,d,weight,source — дельты отношений
    jobs: pd.DataFrame           # seq,t,id,profession,wage_minor — смены работы
    moves: pd.DataFrame          # seq,t,id,district


@dataclass
class World:
    path: Path
    meta: dict[str, str]
    events: pd.DataFrame          # seq,t,date,kind,subject,payload + плоские скалярные поля payload
    llm_calls: pd.DataFrame       # key,kind,model,request,response

    @property
    def name(self) -> str:
        return self.path.stem

    @property
    def end_t(self) -> int:
        n = self.meta.get("now")
        t_ev = int(self.events["t"].max()) if len(self.events) else 0
        return max(int(n), t_ev) if n and n.lstrip("-").isdigit() else t_ev

    @property
    def end_date(self) -> pd.Timestamp:
        return sim_time_to_ts(self.end_t)

    @cached_property
    def fold(self) -> Fold:
        return _fold(self.events)

    # --- удобные таблицы ---------------------------------------------------
    @property
    def residents(self) -> pd.DataFrame:
        return self.fold.residents

    @property
    def wealth(self) -> pd.DataFrame:
        return self.fold.wealth

    @property
    def body(self) -> pd.DataFrame:
        return self.fold.body

    @cached_property
    def actions(self) -> pd.DataFrame:
        return _actions(self.events)

    def snapshot(self, at=None) -> pd.DataFrame:
        """Состояние каждого жителя на дату `at` (по умолчанию конец мира), индекс = id.

        Колонки: cash_minor, health..mood, skill, profession, wage_minor, district, alive.
        Ещё не родившиеся не попадают в таблицу.
        """
        t = self.end_t if at is None else (at if isinstance(at, (int,)) else ts_to_sim_time(at))
        f = self.fold
        res = f.residents.set_index("id")
        out = pd.DataFrame(index=res.index)
        w = f.wealth[f.wealth.t <= t].sort_values("seq").groupby("id").last()["cash_minor"]
        out["cash_minor"] = w
        b = f.body[f.body.t <= t].sort_values("seq").groupby("id").last()[STATS + ["skill"]]
        out = out.join(b)
        j = f.jobs[f.jobs.t <= t].sort_values("seq").groupby("id").last()[["profession", "wage_minor"]]
        out = out.join(j)
        m = f.moves[f.moves.t <= t].sort_values("seq").groupby("id").last()["district"]
        out["district"] = m
        out = out[out.cash_minor.notna()]
        died = res["died_t"]
        out["alive"] = ~((died.reindex(out.index) <= t).fillna(False))
        out["cash_uah"] = out["cash_minor"] / 100.0
        return out


def load_world(path) -> World:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    con = _connect(path)
    try:
        meta = dict(con.execute("SELECT key, value FROM meta").fetchall())
        rows = con.execute("SELECT seq, t, kind, subject, payload FROM events ORDER BY seq").fetchall()
        llm = pd.read_sql_query("SELECT key, kind, model, request, response FROM llm_calls", con)
    finally:
        con.close()
    recs = []
    for seq, t, kind, subject, payload in rows:
        p = json.loads(payload)
        rec: dict[str, Any] = {"seq": seq, "t": t, "kind": kind, "subject": subject, "payload": p}
        for k, v in p.items():
            if k != "type" and not isinstance(v, (dict, list)) and k not in rec:
                rec[k] = v
        recs.append(rec)
    ev = pd.DataFrame.from_records(recs) if recs else pd.DataFrame(columns=["seq", "t", "kind", "subject", "payload"])
    if len(ev):
        ev.insert(2, "date", sim_time_to_ts(ev["t"]))
        ev["subject"] = ev["subject"].astype("Int64")
    return World(path=path, meta=meta, events=ev, llm_calls=llm)


# ---------------------------------------------------------------------------
def _fold(ev: pd.DataFrame) -> Fold:
    st: dict[int, dict] = {}
    wealth, body, flow, rel, jobs, moves = [], [], [], [], [], []
    statics: dict[int, dict] = {}
    deaths: dict[int, tuple[int, str]] = {}
    distress: dict[int, int] = {}

    def bodyrow(seq, t, rid):
        s = st[rid]
        body.append((seq, t, rid, *(s[k] for k in STATS), s["skill"]))

    def cash(seq, t, rid, amount, source):
        if rid not in st:
            return
        st[rid]["cash"] += amount
        wealth.append((seq, t, rid, st[rid]["cash"]))
        flow.append((seq, t, rid, amount, source))

    def delta(seq, t, rid, d, source):
        if rid not in st:
            return
        ty = d.get("type")
        if ty == "cash":
            cash(seq, t, rid, d["amount"], source)
        elif ty == "stat":
            k = d["stat"]
            st[rid][k] = min(100.0, max(0.0, st[rid][k] + d["d"]))
            bodyrow(seq, t, rid)
        elif ty == "relation":
            r = st[rid]["rel"]
            r[d["with"]] = min(1.0, max(-1.0, r.get(d["with"], 0.0) + d["d"]))
            rel.append((seq, t, rid, d["with"], d["d"], r[d["with"]], source))
        elif ty == "move_to":
            st[rid]["district"] = d["district"]
            moves.append((seq, t, rid, d["district"]))
        elif ty == "set_job":
            jobs.append((seq, t, rid, d.get("profession"), d.get("wage_minor", 0)))

    for seq, t, kind, p in zip(ev["seq"], ev["t"], ev["kind"], ev["payload"]):
        if kind == "born":
            rid = p["id"]
            tr, b = p["traits"], p["body"]
            st[rid] = {"cash": p["cash_minor"], "skill": p["skill"], "rel": {}, "district": p["district"], **b}
            statics[rid] = {
                "id": rid, "name": p["name"], "sex": p["sex"], "born_t": p["born"], "born_seq": seq,
                **{f"trait_{k}": v for k, v in tr.items()},
                "skill0": p["skill"], "profession0": p["profession"], "wage0_minor": p["wage_minor"],
                "cash0_minor": p["cash_minor"], "owns_home": p["owns_home"], "lifestyle": p["lifestyle"],
                "district0": p["district"], **{f"{k}0": v for k, v in b.items()},
            }
            wealth.append((seq, t, rid, p["cash_minor"]))
            bodyrow(seq, t, rid)
            jobs.append((seq, t, rid, p["profession"], p["wage_minor"]))
            moves.append((seq, t, rid, p["district"]))
        elif kind == "payday":
            cash(seq, t, p["id"], p["amount_minor"], "payday")
        elif kind == "living_costs":
            cash(seq, t, p["id"], -p["amount_minor"], "living_costs")
        elif kind == "effects":
            for rid, d in p["effects"]:
                delta(seq, t, rid, d, f"effects:{p.get('cause', '')}")
        elif kind == "action_resolved":
            for a in p["actions"]:
                src = f"action:{a['primitive'].get('kind')}"
                for rid, d in a["effects"]:
                    delta(seq, t, rid, d, src)
        elif kind == "distress":
            distress[p["id"]] = distress.get(p["id"], 0) + 1
        elif kind == "died":
            deaths[p["id"]] = (t, p.get("cause", ""))

    res = pd.DataFrame(list(statics.values()))
    if len(res):
        res["died_t"] = res["id"].map(lambda i: deaths.get(i, (None, None))[0]).astype("Float64")
        res["death_cause"] = res["id"].map(lambda i: deaths.get(i, (None, None))[1])
        res["alive"] = res["died_t"].isna()
        res["n_distress"] = res["id"].map(lambda i: distress.get(i, 0))
        res["cash_final_minor"] = res["id"].map(lambda i: st[i]["cash"])
        res["mood_final"] = res["id"].map(lambda i: st[i]["mood"])
        res["district_final"] = res["id"].map(lambda i: st[i]["district"])
    wd = pd.DataFrame(wealth, columns=["seq", "t", "id", "cash_minor"])
    bd = pd.DataFrame(body, columns=["seq", "t", "id", *STATS, "skill"])
    cf = pd.DataFrame(flow, columns=["seq", "t", "id", "amount_minor", "source"])
    rl = pd.DataFrame(rel, columns=["seq", "t", "src", "dst", "d", "weight", "source"])
    jb = pd.DataFrame(jobs, columns=["seq", "t", "id", "profession", "wage_minor"])
    mv = pd.DataFrame(moves, columns=["seq", "t", "id", "district"])
    return Fold(res, wd, bd, cf, rl, jb, mv)


def _actions(ev: pd.DataFrame) -> pd.DataFrame:
    rows = []
    sub = ev[ev["kind"] == "action_resolved"]
    for seq, t, p in zip(sub["seq"], sub["t"], sub["payload"]):
        rid = p["id"]
        for i, a in enumerate(p["actions"]):
            prim = a["primitive"]
            price = a.get("price") or {}
            cash = _delta_cash(a["effects"], rid)
            rows.append({
                "seq": seq, "t": t, "id": rid, "intent": p["intent"], "idx": i,
                "kind": prim.get("kind"),
                "category": prim.get("category") or price.get("category"),
                "tier": prim.get("tier") or price.get("tier"),
                "activity": prim.get("activity"), "to": prim.get("to"),
                "ok": a["ok"], "note": a["note"], "minutes": a["minutes"],
                "price_minor": price.get("minor"), "provenance": price.get("provenance"),
                "confidence": price.get("confidence"), "cash_delta_minor": cash,
                "n_effects": len(a["effects"]),
            })
    cols = ["seq", "t", "id", "intent", "idx", "kind", "category", "tier", "activity", "to", "ok", "note",
            "minutes", "price_minor", "provenance", "confidence", "cash_delta_minor", "n_effects"]
    df = pd.DataFrame(rows, columns=cols)
    if len(df):
        df.insert(2, "date", sim_time_to_ts(df["t"]))
    else:
        df.insert(2, "date", pd.Series(dtype="datetime64[ns]"))
    return df
