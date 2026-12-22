"""Read-only, world-local acceptance lens for sealed fictional R6 saves (stdlib)."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3

CAUSE = "founding_agreement_150_v1"


class Invalid(ValueError):
    pass


def need(test, message):
    if not test:
        raise Invalid(message)


def strict_json(s):
    def unique(items):
        result = {}
        for k, v in items:
            need(k not in result, "duplicate JSON field")
            result[k] = v
        return result
    return json.loads(s, object_pairs_hook=unique)


def statement(row):
    return json.dumps(row, ensure_ascii=True, separators=(",", ":")).encode() + b"\n"


def audit(path):
    """Does not infer a trusted causal origin from a request ID or caller label."""
    path = Path(path).resolve(strict=True)
    for suffix in ("-wal", "-journal"):
        side = Path(str(path) + suffix)
        need(not side.exists() or side.stat().st_size == 0, "requires a sealed, idle copy")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        need(db.execute("PRAGMA quick_check").fetchone() == ("ok",), "damaged SQLite")
        tables = {k for k, in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        need({"events", "meta"} <= tables, "not a native R6 save")
        has = "founding_150_data" in tables
        terms = dict((s, (k, target, op)) for s,k,target,op in db.execute(
            "SELECT seq,request,product,op FROM founding_150_data ORDER BY seq")) if has else {}
        total = len(terms)
        birth = None
        world_rows = hashlib.sha256()
        terms_hash = hashlib.sha256()
        projects, shops, requests = {}, {}, set()
        reflected = 0
        native_app_attempts = Counter()
        seq_end = 0
        types = Counter()
        for seq, minute, kind, subject, raw in db.execute(
                "SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"):
            e = strict_json(raw)
            need(type(seq) is int and seq > seq_end and type(minute) is int, "bad seq/time")
            seq_end = seq
            world_rows.update(statement([seq, minute, kind, subject, raw]))
            typ = e["type"]
            types[kind] += 1
            if birth is None:
                need(seq == 1 and typ == kind == "world_created", "missing initial world event")
                birth = {k:e[k] for k in ("seed","residents","pack_hash","start")}
            else:
                need(typ != "world_created", "two roots in one save")
            if typ == "reflected":
                reflected += len(e["intents"])  # all intent strings; not a count of product ideas
            if typ == "action_resolved":
                for a in e["actions"]:
                    p = a["primitive"]
                    if p["kind"] == "create_work" and p["work"] == "app":
                        native_app_attempts["accepted" if a["ok"] else "refused"] += 1
            is_terms = typ == "effects" and e.get("cause") == CAUSE
            need(is_terms == (seq in terms), f"detached founding evidence at {seq}")
            if is_terms:
                key, target, op_raw = terms.pop(seq)
                terms_hash.update(statement([seq,key,target,op_raw]))
                op = strict_json(op_raw)
                actor, action = e["id"], op["kind"]
                need(type(actor) is int and actor > 0 and kind == "effects" and subject == actor,
                     f"founding index mismatch at {seq}")
                need(isinstance(key,str) and key and key not in requests, "duplicate/empty request")
                requests.add(key)
                if action == "career":
                    need(target == 0, "unexpected career target")
                    continue
                if action == "start":
                    need(target == 0 and op["service"] in ("count","distinct"), "unrecognised start")
                    target = seq
                    projects[target] = {"id":target,"founder":actor,"service":op["service"],
                        "price_minor":op["price_minor"],"trace":[],"work_minutes":0,
                        "materials_minor":0,"ready_seq":None,"closed_seq":None,"buyers":[]}
                need(target in projects, f"unknown project reference at {seq}")
                p = projects[target]
                p["trace"].append({"seq":seq,"at":minute,"actor":actor,"op":action})
                cash = [(a,d["amount"]) for a,d in e["effects"] if d["type"]=="cash"]
                if action == "work":
                    need(cash == [(actor,-75)] and not p["ready_seq"] and not p["closed_seq"],
                         f"missing work/material or post-close work at {seq}")
                    energy = [(a,d["d"]) for a,d in e["effects"] if d["type"]=="stat" and d["stat"]=="energy"]
                    need(energy == [(actor,-3.0)], "wrong native work-time energy effect")
                    p["work_minutes"] += 30
                    p["materials_minor"] += 75
                elif action == "ready":
                    need(p["work_minutes"] >= 90 and not p["ready_seq"] and not p["closed_seq"],
                         f"release without work or duplicate at {seq}")
                    p["ready_seq"] = seq
                elif action == "buy":
                    need(p["ready_seq"] and not p["closed_seq"] and actor not in p["buyers"],
                         f"invalid purchase at {seq}")
                    price=p["price_minor"]
                    need(sum(v for _,v in cash)==0 and sum(-v for a,v in cash if a==actor)==price,
                         "purchase debit differs from price")
                    p["buyers"].append(actor)  # licence, not an observed use
                elif action == "close":
                    need(not p["closed_seq"],"duplicate close")
                    p["closed_seq"]=seq
                else:
                    need(action in {"start","invite","accept","decline","nominate","take_lead",
                                    "leave","cite"}, "unknown lifecycle operation")
            if typ == "appstores_v1":
                r=e["record"]; q=r["request"]; k=q["intent"]["kind"]
                need(kind==typ and subject is None and q["now"]==minute, "store index/time mismatch")
                key=(q["product"]["owner"],q["product"]["work"])
                if k=="open_shop":
                    need(key not in shops,"duplicate storefront")
                    shops[key]={"visits":[],"editions":[]}
                s=shops.get(key)
                if k in ("open_web","open_client","release","recall"):
                    need(s is not None, "store event before storefront")
                    if k in ("release","recall"):
                        s["editions"].append([seq,k,q["intent"]["version"]])
                    elif q["actor"]!=key[0]:
                        s["visits"].append([seq,minute//1440,q["actor"]])
        need(birth is not None and not terms,"empty world or orphan founding receipt")
        meta=dict(db.execute("SELECT key,value FROM meta WHERE key IN ('net97_catalog','now')"))
        need("now" in meta, "missing native clock")
        catalog = strict_json(meta["net97_catalog"]) if "net97_catalog" in meta else None
        if catalog is not None:
            need(catalog.get("version")==1 and catalog.get("mode") in ("empty","modern","calendar","off"),
                 "unrecognised catalog settings")
        store_summary=[]
        for (owner,work),s in sorted(shops.items()):
            days=defaultdict(set)
            for _,day,who in s["visits"]:days[who].add(day)
            store_summary.append(dict(owner=owner,work=work,explicit_opens=len(s["visits"]),
                unique=len(days),repeat_different_days=sum(len(v)>=2 for v in days.values()),
                editions=s["editions"],visit_refs=[x[0] for x in s["visits"]]))
        return dict(world=birth,now=int(meta["now"]),catalog=catalog,seq_end=seq_end,
            event_sha256=world_rows.hexdigest(),terms_sha256=terms_hash.hexdigest(),terms=total,
            reflected_intent_strings=reflected,app_work_attempts=dict(native_app_attempts),
            projects=list(projects.values()),storefronts=store_summary,
            founding_uses=None,native_links_founding_to_store=None,
            month_accepted=False,closed_before_ready=sum(bool(p["closed_seq"] and not p["ready_seq"]) for p in projects.values()))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("sealed_save",type=Path)
    try:
        print(json.dumps(audit(p.parse_args().sealed_save),ensure_ascii=False,indent=2))
    except (OSError,sqlite3.Error,ValueError,KeyError,TypeError) as e:
        p.exit(2,f"NOT VERIFIED: {e}\n")
