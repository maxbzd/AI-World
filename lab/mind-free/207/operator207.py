"""Offline, zero-credential operator. No remote backend is compiled into this lab."""
import argparse
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path

REV = "cdbee75f17c01a7cc42f958dc650907174af0554"
sys.path.insert(0,str(Path(__file__).resolve().parent))
import smoke207
NB = "AI-World-Mind.ipynb"
LIMIT = 4 * 1024 * 1024
FAULTS = ("lost-reply", "lost-before", "rate-limit", "revoked", "oom", "crash", "wrong-version",
          "wrong-run", "tamper", "extra", "missing", "oversize", "quota", "public", "timeout")

class Refused(ValueError):
    pass

def require(ok, message):
    if not ok:
        raise Refused(message)

def enc(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()

def sha(data):
    return hashlib.sha256(data).hexdigest()

def strict_json(raw):
    def pairs(rows):
        out = {}
        for k, v in rows:
            require(k not in out, "duplicate JSON key")
            out[k] = v
        return out
    def bad(_):
        raise Refused("non-finite JSON")
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=bad)

def file_bytes(path, limit=LIMIT):
    require(not path.is_symlink() and path.is_file() and path.stat().st_size <= limit,
            "not a regular bounded file")
    with path.open("rb") as f:
        data = f.read(limit + 1)
    require(len(data) <= limit, "size limit")
    return data

def put(p, obj):
    p.write_bytes(enc(obj))

def db(path):
    con = sqlite3.connect(path, timeout=12)
    con.row_factory = sqlite3.Row
    return con

def init(root):
    # Refuse reuse, including partial initialisation. Never reset receipts.
    root.mkdir(mode=0o700, parents=False, exist_ok=False)
    pkg = root / "inputs"
    pkg.mkdir()
    notebook = {"nbformat":4,"nbformat_minor":5,"metadata":{},"cells":[
        {"cell_type":"markdown","metadata":{},"id":"mock-207","source":["Synthetic fixture only."]}]}
    put(pkg/NB, notebook)
    # These are labelled mock identities, not a real commit/admission.
    bundle = {"schema":1,"commit":"2"*40,"model_revision":REV,"mode":"smoke","run_id":"mock207",
              "files":{NB:sha((pkg/NB).read_bytes())}}
    put(root/"bundle.json", bundle)
    receipt = {"fixture_only":True,"auditor":206,"admitted":True,"bundle_sha256":sha(enc(bundle)),
               "synthetic_only":True,"no_secrets":True,"no_telemetry":True,"offline_gpu":True}
    put(root/"mock-audit.json",receipt)
    put(root/"mock-policy.json",{"allowed":False,"private":True,"free":True,"accelerator":"T4",
        "count":1,"quota_gpu_seconds":3600,"provider_hard_timeout_seconds":300,
        "operator_budget_gpu_seconds":3600,"max_submissions":1,"max_polls":8})
    with db(root/"ledger.sqlite") as c:
        c.execute("""create table run(id integer primary key check(id=1), bundle text, run_id text,
            phase text, created integer, last integer, deadline integer, polls integer,
            job text, version integer, note text, handoff text)""")
    with db(root/"service.sqlite") as c:
        c.execute("""create table job(id integer primary key check(id=1), bundle text unique,
                    run_id text, version integer, hard_stop integer, stopped integer, receipt text)""")

def checked(root):
    braw = file_bytes(root/"bundle.json")
    b = strict_json(braw)
    audit = strict_json(file_bytes(root/"mock-audit.json"))
    digest = sha(braw)
    require(audit == {"fixture_only":True,"auditor":206,"admitted":True,"bundle_sha256":digest,
              "synthetic_only":True,"no_secrets":True,"no_telemetry":True,"offline_gpu":True}, "audit mismatch")
    require(set(b)=={"schema","commit","model_revision","mode","run_id","files"} and b["schema"]==1
        and re.fullmatch("[0-9a-f]{40}", b["commit"]) and b["model_revision"]==REV
        and b["mode"]=="smoke" and re.fullmatch("[A-Za-z0-9_-]{1,64}",b["run_id"]), "bundle rejected")
    pkg=root/"inputs"
    require(pkg.is_dir() and not pkg.is_symlink() and set(b["files"])=={NB}
            and {p.name for p in pkg.iterdir()}=={NB}, "unexpected inputs")
    raw=file_bytes(pkg/NB)
    require(sha(raw)==b["files"][NB], "notebook hash mismatch")
    require(strict_json(raw)["nbformat"]==4, "not notebook v4")
    return b,digest

def policy(root):
    p=strict_json(file_bytes(root/"mock-policy.json"))
    require(p["allowed"] is True and p["private"] is True and p["free"] is True, "no private free authorization")
    for k in ("count","quota_gpu_seconds","provider_hard_timeout_seconds","operator_budget_gpu_seconds","max_submissions","max_polls"):
        require(type(p[k]) is int, "unknown quota or limits")
    require(p["accelerator"]=="T4" and p["count"]==1 and p["max_submissions"]==1
            and 1 <= p["max_polls"] <= 8
            and 0 < p["provider_hard_timeout_seconds"] * p["count"] <= min(p["operator_budget_gpu_seconds"],
                         p["quota_gpu_seconds"],3600), "unenforceable budget")
    return p

def fake_result(b):
    # No text generation. Payload values below exercise mechanics only.
    rows=[{"case_id":case,"seed":smoke207.EXPECTED_SEED,"latency_ms":0,"status":"ok","method":"rules",
           "model_revision":"fixture-rules-v1","output":{"intent":"Mock intent","first_step":"Mock step",
               "rationale":"Synthetic transport fixture only.","abstain":case=="smoke-stop"}}
          for case in smoke207.EXPECTED_CASES]
    summary=f"method,status,count\nrules,ok,{len(rows)}\n".encode()
    report = {"schema_version":1,"run_id":b["run_id"],"mode":"smoke","state":"smoke_complete",
              "rows":rows,"model_revision":"fixture-rules-v1","provenance":{"fixture_only":True},
              "real_model_calls":0,"paid_calls":0,"cloud_submissions":0,"planned_rows":len(rows),
              "summary_sha256":sha(summary)}
    return {"report.json":enc(report),"summary.csv":summary}

def manifest(files):
    return {n:{"bytes":len(x),"sha256":sha(x)} for n,x in files.items()}

def submit(svc,b,digest,deadline):
    # One independent service transaction. Receipts survive a lost client reply.
    job=svc.execute("select * from job where id=1").fetchone()
    if not job:
        receipt={"bundle":digest,"run_id":b["run_id"],"job":"mock-job-1","version":1,
                 "files":manifest(fake_result(b))}
        svc.execute("insert into job values(1,?,?,1,?,0,?)",(digest,b["run_id"],deadline,enc(receipt)))
    else:
        require(job["bundle"]==digest and job["run_id"]==b["run_id"], "occupied service slot")

def ingest(b,digest,receipt,files):
    require(set(receipt)=={"bundle","run_id","job","version","files"}
            and receipt["bundle"]==digest and receipt["run_id"]==b["run_id"]
            and receipt["job"]=="mock-job-1" and type(receipt["version"]) is int
            and receipt["version"]==1,"receipt belongs to another job")
    require(set(files)=={"report.json","summary.csv"} and set(receipt["files"])==set(files),"unexpected outputs")
    require(all(0 < len(x) <= LIMIT for x in files.values()),"result size limit")
    require(manifest(files)==receipt["files"],"result hash/size mismatch")
    smoke=smoke207.validate(files["report.json"],files["summary.csv"],b["run_id"],
                           {n:receipt["files"][n]["sha256"] for n in files})
    return {"for":206,"smoke_contract_commit":smoke["smoke_contract_commit"],"fixture_only":True,"bundle_sha256":digest,"package_commit":b["commit"],
            "model_revision":b["model_revision"],"run_id":b["run_id"],"job":"mock-job-1","version":1,
            "outputs":receipt["files"],"attempts":{"rules":smoke["rules_rows"],"base":0,"adapter":0},
            "external_calls":0,"gpu_seconds":0,"quality":"not measured"}

def status(root):
    require((root/"ledger.sqlite").is_file(),"not initialised")
    with db(root/"ledger.sqlite") as c:
        row=c.execute("select * from run").fetchone()
    out=dict(row) if row else {"phase":"unused"}
    if out.get("handoff"):
        out["handoff"]=strict_json(out["handoff"])
    if out["phase"]=="complete" and (out["handoff"] or {}).get("smoke_contract_commit")!=smoke207.CONTRACT_COMMIT:
        out.update(phase="rejected", note="legacy receipt; current smoke contract not checked", handoff=None)
    return out

def tick(root,now,fault=None,cancel=False):
    require((root/"ledger.sqlite").is_file(),"not initialised")
    # Separate cross-process mutex: its transaction survives the durable intent
    # commit but is released automatically on process death.
    with db(root/"scheduler.sqlite") as lock:
        lock.execute("begin immediate")
        _tick_locked(root,now,fault,cancel)

def _tick_locked(root,now,fault=None,cancel=False):
    require(type(now) is int and now>=0,"invalid clock")
    require((root/"ledger.sqlite").is_file() and (root/"service.sqlite").is_file(),"not initialised")
    with db(root/"ledger.sqlite") as c, db(root/"service.sqlite") as svc:
        c.execute("begin immediate")
        row=c.execute("select * from run").fetchone()
        if row and row["phase"] in ("complete","stopped","rejected"):
            return
        def phase(state,note):
            c.execute("update run set phase=?,note=?,last=? where id=1",(state,note,now))
        def stop(note):
            svc.execute("update job set stopped=1 where id=1")
            phase("stopped",note)
        if row:
            require(now>=row["last"],"clock regression")
        if cancel:
            if row: stop("operator cancelled")
            else:
                c.execute("insert into run values(1,'','','stopped',?,?,?,0,null,null,'operator cancelled',null)",(now,now,now))
            return
        try:
            b,digest=checked(root)
            p=policy(root)
        except (ValueError,KeyError,TypeError,OSError) as exc:
            if not row: raise Refused(str(exc)) from exc
            stop("admission or permission changed")
            return
        if row and row["bundle"]!=digest:
            stop("do not replace approved input")
            return
        if fault in ("revoked","quota","public"):
            if row: stop(fault); return
            raise Refused(fault)
        if not row:
            deadline=now+p["provider_hard_timeout_seconds"]
            c.execute("insert into run values(1,?,?, 'intent',?,?,?,0,null,null,'reconcile before retry',null)",
                      (digest,b["run_id"],now,now,deadline))
            # Commit intent before any submission; no blind resubmission after crash.
            c.commit()
            if fault=="lost-before": return
            c.execute("begin immediate")
            row=c.execute("select * from run").fetchone()
            if row["phase"]!="intent": return
            submit(svc,b,digest,deadline)
            svc.commit()
            if fault=="lost-reply": return
            c.execute("update run set phase='queued',job='mock-job-1',version=1,note='accepted' where id=1")
            return
        if now>=min(row["deadline"],row["created"]+p["provider_hard_timeout_seconds"]) or fault=="timeout":
            stop("provider deadline")
            return
        if row["polls"]>=p["max_polls"]:
            stop("poll cap")
            return
        c.execute("update run set polls=polls+1,last=? where id=1",(now,))
        if fault=="rate-limit":
            phase(row["phase"],"429; next scheduled tick only"); return
        job=svc.execute("select * from job where id=1").fetchone()
        if row["phase"]=="intent":
            if not job:
                stop("submission outcome unknown; do not resubmit")
            elif job["bundle"]==digest and job["run_id"]==b["run_id"] and not job["stopped"]:
                c.execute("update run set phase='queued',job='mock-job-1',version=?,note='reconciled' where id=1",
                          (job["version"],))
            else: stop("job mismatch")
            return
        if not job or job["stopped"] or job["bundle"]!=digest or job["run_id"]!=b["run_id"] or job["version"]!=row["version"]:
            stop("job changed"); return
        if fault in ("oom","crash"):
            stop(fault); return
        if row["phase"]=="queued":
            phase("running","simulated GPU only"); return
        require(row["phase"]=="running","unknown phase")
        files=fake_result(b)
        receipt=strict_json(job["receipt"])
        if fault=="wrong-version": receipt["version"]+=1
        elif fault=="wrong-run": receipt["run_id"]+="other"
        elif fault=="tamper": files["report.json"]+=b" "
        elif fault=="extra": files["adapter.zip"]=b"not requested"
        elif fault=="missing": del files["summary.csv"]
        elif fault=="oversize": files["summary.csv"]=b"0"*(LIMIT+1)
        try: handoff=ingest(b,digest,receipt,files)
        except (ValueError,KeyError,TypeError) as exc:
            phase("rejected",str(exc)); return
        c.execute("update run set phase='complete',note='offline receipt',handoff=? where id=1",(enc(handoff),))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["init","allow-mock","step","cycle","status","cancel"])
    parser.add_argument("root",type=Path)
    parser.add_argument("--now",type=int,default=0,help="synthetic monotonic seconds")
    parser.add_argument("--fault",choices=FAULTS)
    a=parser.parse_args()
    try:
        if a.command=="init": init(a.root)
        elif a.command=="allow-mock":
            p=strict_json(file_bytes(a.root/"mock-policy.json"));p["allowed"]=True;put(a.root/"mock-policy.json",p)
        elif a.command=="cycle":
            # Local fixture only, no wait loop or remote process.
            for now in range(a.now,a.now+11):
                tick(a.root,now)
                if status(a.root)["phase"] in ("complete","rejected","stopped"):
                    break
            else: raise Refused("bounded offline cycle failed to finish")
        elif a.command in ("step","cancel"): tick(a.root,a.now,a.fault,a.command=="cancel")
        print(json.dumps(status(a.root),ensure_ascii=False,sort_keys=True))
    except (ValueError,KeyError,TypeError,OSError,sqlite3.Error) as e:
        parser.exit(2,f"refused: {e}\n")

if __name__=="__main__":
    main()
