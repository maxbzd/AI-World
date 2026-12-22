"""Read-only, world-local acceptance lens for sealed fictional R6 saves (stdlib)."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import os
import re
import subprocess
import tempfile
from rights import Invalid,Team,need,pid

CAUSE = "founding_agreement_150_v1"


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


def activity_windows(shops, start, now):
    """Tracked opens only, not total market share: a multihomer counts once per app."""
    windows=[]
    for end in (now-43200, now):
        begin=end-43200
        pairs=Counter()
        humans=set()
        for key,shop in shops.items():
            people={who for _,minute,who in shop["visits"] if begin<minute<=end}
            if people:pairs[key]=len(people)
            humans.update(people)
        maximum=max(pairs.values(),default=0);total=sum(pairs.values())
        leaders=[list(k) for k,n in sorted(pairs.items()) if n==maximum]
        windows.append({"from_exclusive":begin,"to_inclusive":end,"fully_observed":begin>=start,
            "active_people":len(humans),"active_app_people_pairs":total,"leaders":leaders,
            "largest_share":None if not total else [maximum,total]})
    # Two complete non-empty windows showing every observed user-app pair on ONE same service;
    # not proof of a legal monopoly, commercial dominance, or zero unobserved users elsewhere.
    usable=all(w["fully_observed"] and w["active_app_people_pairs"] for w in windows)
    sustained=None if not usable else all(len(w["leaders"])==1 and w["largest_share"][0]==w["largest_share"][1]
                  for w in windows) and windows[0]["leaders"]==windows[1]["leaders"]
    return {"windows":windows,"all_tracked_activity_on_one_product_twice":sustained}

def verify_stores(db, store_bin, shops, end, now):
    # Native read-only host checks actual residents, published works, permissions, licences,
    # original member/owner at event time, revision, expected cost, snapshot and final receipt seal.
    # Do NOT choose commands from the save. A caller explicitly provides its verified R6 binary.
    if not shops:return
    need(store_bin is not None,"store receipts require --store-bin from the pinned native build")
    binary=Path(store_bin).resolve(strict=True)
    need(binary.name=="aiworld-appstores","expected the native aiworld-appstores verifier")
    seal=db.execute("SELECT value FROM meta WHERE key='appstores149_seal_v1'").fetchone()
    need(seal is not None,"missing native storefront receipt seal")
    with tempfile.TemporaryDirectory(prefix="155-native-replay-") as tmp:
        snapshot=Path(tmp)/"sealed.db"
        with closing(sqlite3.connect(snapshot)) as target:db.backup(target)
        for (owner,work),rows in shops.items():
            r=subprocess.run([str(binary),"--db",str(snapshot),"view","--owner",str(owner),"--work",str(work)],
                env=dict(os.environ,AIWORLD_APPSTORES="1"),capture_output=True,text=True,timeout=90)
            need(r.returncode==0,"native storefront receipt replay rejected")
            v=strict_json(r.stdout)
            need(v.get("simulation") is True and v.get("revision")==end and v.get("now")==now
                 and v.get("product")=={"owner":owner,"work":work} and isinstance(v.get("snapshot"),str)
                 and len(v["snapshot"])==16, "native receipt snapshot does not match")
            if v.get("shop") is not None:
                need(v["shop"]["known_unique_users"]==len(rows["native_readers"]),
                     "native reader accounting disagrees")

# SHA-256 of the actual joint native host used in the published measurements. A
# separately built host may be explicitly pinned by the operator, never by the save.
MEASURED_GAME_SHA256 = "d5ab6783129c19cc0ca1d48699daa84a38ccc3982d43de2483bed2cbb709d94a"

def verify_founding(db, game_bin, expected, types):
    need(game_bin is not None, "founding receipts require --game-bin for complete native replay")
    binary = Path(game_bin).resolve(strict=True)
    expected = expected if expected is not None else os.environ.get("PRODUCTCHECK_GAME_SHA256", MEASURED_GAME_SHA256)
    need(re.fullmatch(r"[a-f0-9]{64}",expected) and binary.is_file(), "invalid founding host pin")
    with binary.open("rb") as f: actual=hashlib.file_digest(f,"sha256").hexdigest()
    need(actual == expected, "founding native binary SHA-256 differs from trusted pin")
    # Same immutable read transaction as the reducer. The native command can only
    # open this private SQLite backup, not the source, and has no write-back path.
    with tempfile.TemporaryDirectory(prefix="155-founding-replay-") as tmp:
        snapshot=Path(tmp)/"sealed.db"
        with closing(sqlite3.connect(snapshot)) as target:db.backup(target)
        pack=Path(__file__).resolve().parents[3]/"data/world/kyiv-2019"
        try:
            host=subprocess.run([str(binary),"report","--pack",str(pack),"--db",str(snapshot),"--sample","0"],
                capture_output=True,text=True,timeout=120)
        except subprocess.TimeoutExpired as ex:
            raise Invalid("native founding replay timed out") from ex
        need(host.returncode==0, "native founding replay rejected: "+host.stderr.strip()[:500])
        rows=re.findall(r"^  (\S+)\s+(\d+)\s*$",host.stdout,flags=re.MULTILINE)
        counts={k:int(n) for k,n in rows}
        need(len(rows)==len(counts) and counts==dict(types) and
             re.search(r"Слепок состояния: [a-f0-9]{16}",host.stdout),
             "native founding report does not cover the whole event log")

    return actual

def audit(path, *, store_bin=None, game_bin=None, game_sha256=None):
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
        teams, employee_only, born, alive, shop_requests = {}, set(), set(), set(), set()
        reflected = 0
        native_app_attempts = Counter()
        seq_end = 0
        types = Counter()
        for seq, minute, kind, subject, raw in db.execute(
                "SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"):
            e = strict_json(raw)
            need(type(seq) is int and seq == seq_end + 1 and type(minute) is int, "bad seq/time")
            seq_end = seq
            world_rows.update(statement([seq, minute, kind, subject, raw]))
            typ = e["type"]
            watched={"world_created","reflected","action_resolved","effects","appstores_v1"}
            if typ in watched or kind in watched:
                need(kind==typ,f"payload/index mismatch at {seq}")
            types[kind] += 1
            if birth is None:
                need(seq == 1 and typ == kind == "world_created", "missing initial world event")
                birth = {k:e[k] for k in ("seed","residents","pack_hash","start")}
            else:
                need(typ != "world_created", "two roots in one save")
            if typ=="born":
                need(kind==typ and pid(e.get("id")) and subject==e["id"] and e["id"] not in born,"invalid resident birth")
                born.add(e["id"]);alive.add(e["id"])
            if typ=="died":
                need(e.get("id") in alive,"death without prior living resident")
                alive.remove(e["id"])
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
                need(pid(actor) and actor in alive and kind == "effects" and subject == actor,
                     f"founding index mismatch at {seq}")
                need(isinstance(key,str) and key and key not in requests, "duplicate/empty request")
                requests.add(key)
                effects=e["effects"]
                if action == "career":
                    need(target == 0 and effects==[], "unexpected career target/effects")
                    allowed=op.get("allow_founding")
                    need(type(allowed) is bool and (actor in employee_only)==allowed, "invalid career transition")
                    if allowed:employee_only.remove(actor)
                    else:
                        employee_only.add(actor)
                        for team in teams.values():team.offers.pop(actor,None)
                    continue
                minutes={"start":15,"work":30,"ready":10}.get(action,2)
                energy=[(a,d["d"]) for a,d in effects if d.get("type")=="stat" and d.get("stat")=="energy"]
                need(energy==[(actor,-minutes/10)],f"invalid native time/energy cost at {seq}")
                cash=[(a,d["amount"]) for a,d in effects if d.get("type")=="cash"]
                need(len(effects)==1+len(cash) and all(type(a) is int and type(v) is int for a,v in cash),
                     "unexpected founding effect")
                if action not in ("work","buy"):need(not cash,"unexpected cash transfer")
                if action == "start":
                    need(target==0 and op["service"] in ("count","distinct") and
                         type(op["price_minor"]) is int and 1<=op["price_minor"]<=1000000,
                         "unrecognised founding terms")
                    need(actor not in employee_only, "employee-only founder")
                    target = seq
                    teams[target]=Team(actor,op.get("form"))
                    projects[target] = {"id":target,"founder":actor,"service":op["service"],
                        "price_minor":op["price_minor"],"trace":[],"work_minutes":0,
                        "materials_minor":0,"ready_seq":None,"closed_seq":None,"buyers":[]}
                need(target in projects, f"unknown project reference at {seq}")
                p = projects[target]
                if action in ("invite","nominate"):need(op.get("resident") in alive,"target resident unavailable")
                teams[target].step(op,actor,p,employee_only)
                p["trace"].append({"seq":seq,"at":minute,"actor":actor,"op":action})
                if action == "work":
                    need(cash == [(actor,-75)] and not p["ready_seq"] and not p["closed_seq"],
                         f"missing work/material or post-close work at {seq}")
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
                    teams[target].expect_payment(price,actor,cash)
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
                actor=q.get("actor");rid=q.get("request_id");rev=q.get("revision")
                need(pid(actor) and actor in alive, "store actor is not an observed resident")
                need(type(rev) is int and rev==seq-1 and isinstance(rid,str) and rid and (q.get("world_id"),rid) not in shop_requests,
                     "unlinked/duplicate storefront request")
                shop_requests.add((q.get("world_id"),rid))
                need(type(r.get("paid_minor")) is int and r["paid_minor"]>=0 and type(q.get("approved_minor")) is int,
                     "missing native receipt/accounting fields")
                key=(q["product"]["owner"],q["product"]["work"])
                need(all(pid(i) for i in key) and key[0] in born,"unknown product owner or work")
                if k=="open_shop":
                    need(key not in shops,"duplicate storefront")
                    shops[key]={"visits":[],"editions":[],"versions":set(),"recalled":set(),"native_readers":set()}
                s=shops.get(key)
                if k in ("open_web","open_client","release","recall"):
                    need(s is not None, "store event before storefront")
                    if k in ("release","recall"):
                        version=q["intent"]["version"]
                        need(type(version) is int and version>0,"invalid edition")
                        group="versions" if k=="release" else "recalled"
                        need(version not in s[group] and (k=="release" or version in s["versions"]),
                             "duplicate or nonexistent edition")
                        s[group].add(version);s["editions"].append([seq,k,version])
                    else:
                        s["native_readers"].add(actor)
                        if actor!=key[0]:s["visits"].append([seq,minute,actor])
        need(birth is not None and not terms,"empty world or orphan founding receipt")
        watermark = db.execute("SELECT seq FROM sqlite_sequence WHERE name='events'").fetchone()
        need(watermark == (seq_end,), "native event watermark differs from last row")
        meta=dict(db.execute("SELECT key,value FROM meta WHERE key IN ('net97_catalog','now')"))
        need("now" in meta, "missing native clock")
        catalog = strict_json(meta["net97_catalog"]) if "net97_catalog" in meta else None
        if catalog is not None:
            need(catalog.get("version")==1 and catalog.get("mode") in ("empty","modern","calendar","off"),
                 "unrecognised catalog settings")
        attestation=verify_founding(db,game_bin,game_sha256,types) if total else None
        if types["appstores_v1"]:
            need(shops,"store event without a registered storefront")
            verify_stores(db,store_bin,shops,seq_end,int(meta["now"]))
        store_summary=[]
        for (owner,work),s in sorted(shops.items()):
            days=defaultdict(set)
            for _,minute,who in s["visits"]:days[who].add(minute//1440)
            store_summary.append(dict(owner=owner,work=work,explicit_opens=len(s["visits"]),
                unique=len(days),repeat_different_days=sum(len(v)>=2 for v in days.values()),
                editions=s["editions"],visit_refs=[x[0] for x in s["visits"]]))
        return dict(founding_native_sha256=attestation,world=birth,now=int(meta["now"]),catalog=catalog,seq_end=seq_end,
            event_sha256=world_rows.hexdigest(),terms_sha256=terms_hash.hexdigest(),terms=total,
            reflected_intent_strings=reflected,app_work_attempts=dict(native_app_attempts),
            projects=list(projects.values()),storefronts=store_summary,
            market_activity=activity_windows(shops,birth["start"],int(meta["now"])),
            founding_uses=None,native_links_founding_to_store=None,
            closed_before_ready=sum(bool(p["closed_seq"] and not p["ready_seq"]) for p in projects.values()))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("sealed_save",type=Path)
    p.add_argument("--store-bin",type=Path,help="verified native aiworld-appstores (required for store receipts)")
    p.add_argument("--game-bin",type=Path,help="trusted aiworld, mandatory for founding receipts")
    p.add_argument("--game-sha256",help="explicit independent pin for a verified rebuild (otherwise measured SHA)")
    args=p.parse_args()
    try:
        print(json.dumps(audit(args.sealed_save,store_bin=args.store_bin,game_bin=args.game_bin,game_sha256=args.game_sha256),ensure_ascii=False,indent=2))
    except (OSError,sqlite3.Error,ValueError,KeyError,TypeError) as e:
        p.exit(2,f"NOT VERIFIED: {e}\n")
