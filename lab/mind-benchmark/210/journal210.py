"""One durable submission intent per journal. Each call is one bounded transition."""
import argparse
import contextlib
import dataclasses
import fcntl
import json
import sqlite3
from pathlib import Path

from operator210 import (KaggleClient, LocalProtocol, REF, Stop, Ticket, canonical,
                         connect, decode, digest, integer, output_files, require, source_bytes)

TERMINAL = {"DONE", "BLOCKED", "EXPIRED", "CANCEL_REQUESTED", "CANCEL_UNKNOWN"}
SCHEMA = """create table if not exists job(
 id integer primary key check(id=1), key text unique, fingerprint text, source text,
 target text, deadline integer, max_gpu_seconds integer, price integer,
 phase text, remote_version integer, kernel_id integer, last_time integer,
 polls integer default 0, reason text, receipt blob)"""

def step(root, ticket, now, *, fault="", cancel=False, live=False, clock=None):
    # All real requests, including probes, are disallowed BEFORE creating state.
    require(not live, "live transport disabled")
    ticket.validate()
    require(integer(now) and now>=0, "clock")
    root=Path(root)
    root.mkdir(exist_ok=True, parents=True)
    with (root/"operator.lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with contextlib.closing(connect(root/"journal.sqlite")) as db:
            db.execute(SCHEMA)
            finger=digest(canonical(dataclasses.asdict(ticket)))
            source=digest(source_bytes(ticket.job_key))
            row=db.execute("select * from job where id=1").fetchone()
            new=row is None
            if new:
                require(now<ticket.deadline and not cancel, "expired or no job")
                with db:
                    db.execute("insert into job(id,key,fingerprint,source,target,deadline,max_gpu_seconds,"
                               "price,phase,last_time,reason) values(1,?,?,?,?,?,?,?,'INTENT',?,'')",
                               (ticket.job_key,finger,source,REF,ticket.deadline,ticket.max_gpu_seconds,
                                ticket.price_cents,now))
                row=db.execute("select * from job where id=1").fetchone()
            require(row["fingerprint"]==finger and row["source"]==source and row["key"]==ticket.job_key,
                    "ticket changed")
            require(now>=row["last_time"], "clock moved backwards")
            def phase(state,reason="",receipt=None):
                with db:
                    db.execute("update job set phase=?,reason=?,last_time=?,receipt=?",
                               (state,reason,now,canonical(receipt) if receipt is not None else None))
                return state
            state=row["phase"]
            if state in TERMINAL and not (state=="EXPIRED" and cancel):
                if state == "DONE": inspect(root)
                return state
            with db: db.execute("update job set last_time=?", (now,))
            transport=LocalProtocol(root,ticket.job_key,fault)
            client=KaggleClient(transport)
            def cutoff():
                current=clock() if clock else now
                require(integer(current) and now<=current<ticket.deadline,"expired during operation")
                return current
            try:
                if state=="CANCELLING":
                    return phase("CANCEL_UNKNOWN","interrupted cancellation; never resubmit")
                if new:
                    if fault=="die-before-push": raise SystemExit(7)
                    timeout=min(ticket.max_gpu_seconds,ticket.deadline-cutoff())
                    reply=client.push(ticket,timeout)
                    require(not reply.get("error") and not any(v for k,v in reply.items()
                            if k.startswith("invalid")) and reply.get("ref")==REF and
                            integer(reply.get("versionNumber")) and reply["versionNumber"]==1 and
                            integer(reply.get("kernelId")) and reply["kernelId"]>0,
                            "unexpected save response")
                    if fault=="die-after-push": raise SystemExit(7)
                    with db: db.execute("update job set kernel_id=?", (reply["kernelId"],))
                    # Always verify the returned identity; never trust last/latest.
                # A fresh, reserved per-job slug with expected first version and exact
                # embedded source+run key is a simulation premise, not a Kaggle guarantee.
                if now>=ticket.deadline and not cancel:
                    return phase("EXPIRED","no download after deadline; remote stop not proven")
                client.identity(1,source)
                with db: db.execute("update job set remote_version=1")
                if cancel:
                    binding=transport.binding()
                    require(binding is not None,"missing session binding")
                    phase("CANCELLING")
                    client.cancel(1,binding)
                    return phase("CANCEL_REQUESTED","provider acknowledgment only")
                cutoff()
                if new or state=="INTENT":
                    return phase("SUBMITTED")
                require(row["polls"]<8, "poll limit; no automatic resubmission")
                with db: db.execute("update job set polls=polls+1")
                remote=client.status(1)
                if remote in {"QUEUED","RUNNING"}:
                    return phase("WAIT",remote)
                require(remote=="COMPLETE","not completed")
                cutoff()
                # Trust anchors are derived in the local audit fixture, not from
                # the returned listing or the result claiming its own checksum.
                expected={k:digest(v) for k,v in output_files(ticket.job_key).items()}
                report=client.fetch(1,expected,ticket.job_key)
                cutoff()
                receipt={"format":"aiworld/offline-receipt/1","transport":"local-serialized-sdk-fixture",
                         "key":ticket.job_key,"source_sha256":source,"template_sha256":ticket.source_sha256,
                         "ref":REF,"version":1,"deadline":ticket.deadline,
                         "max_gpu_seconds":ticket.max_gpu_seconds,"max_price_cents":ticket.price_cents,
                         "artifacts":expected,"verified":report,"cloud_admission":False,
                         "real_remote_jobs":0,"real_gpu_seconds":0,"real_spend":0}
                return phase("DONE",receipt=receipt)
            except TimeoutError:
                recorded=db.execute("select phase from job").fetchone()[0]
                if recorded=="CANCELLING":
                    return phase("CANCEL_UNKNOWN","cancel acknowledgment lost; no resubmission")
                if not new and recorded not in {"INTENT"}:
                    return phase("WAIT","read timeout; no new submission")
                # Persisted INTENT survives a lost response on either side of commit.
                # The next signal may ONLY reconcile, never post again.
                return phase("INTENT","ambiguous submission; reconcile exactly once")
            except (Stop, KeyError, TypeError, ValueError, UnicodeError) as exc:
                return phase("BLOCKED",str(exc))

def inspect(root):
    path=Path(root)/"journal.sqlite"
    require(path.is_file(),"journal missing")
    with contextlib.closing(connect(path)) as db:
        row=dict(db.execute("select * from job where id=1").fetchone())
    row["receipt"]=decode(row["receipt"]) if row["receipt"] else None
    if row["phase"]=="DONE":
        r=row["receipt"]
        require(type(r) is dict and r.get("format")=="aiworld/offline-receipt/1"
                and r.get("cloud_admission") is False and r.get("key")==row["key"]
                and r.get("source_sha256")==row["source"]==digest(source_bytes(row["key"]))
                and r.get("ref")==row["target"]==REF and r.get("version")==row["remote_version"]==1
                and r.get("verified",{}).get("launch_authorization") is False
                and r.get("verified",{}).get("rules_rows")==3
                and r.get("artifacts")=={k:digest(v) for k,v in output_files(row["key"]).items()}
                and all(type(r.get(k)) is int and r[k]==0 for k in ("real_gpu_seconds","real_spend","real_remote_jobs")),
                "inconsistent saved receipt")
    return row

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=["step","cancel","show","live"])
    p.add_argument("root",type=Path)
    p.add_argument("--now",type=int,default=1000,help="explicit synthetic clock")
    p.add_argument("--fault",default="",choices=["","lost-before","lost-after","die-before-push",
                   "die-after-push","no-session","foreign-source","foreign-version","public","queued",
                   "running","error","revoked","rate-limit","missing","page","wrong-url","corrupt","stale","extra"])
    a=p.parse_args()
    try:
        if a.action!="show":
            step(a.root,Ticket(),a.now,cancel=a.action=="cancel",fault=a.fault,live=a.action=="live")
        obj=inspect(a.root)
        print(json.dumps(obj,ensure_ascii=False,sort_keys=True))
        return 2 if obj["phase"] in {"BLOCKED","EXPIRED","CANCEL_UNKNOWN"} else 0
    except (OSError, ValueError, sqlite3.Error) as exc:
        print("refused:",exc)
        return 2

if __name__=="__main__":
    raise SystemExit(main())
