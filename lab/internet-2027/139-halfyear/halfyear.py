"""Observe native AI World runs. This module never opens an owner's profile."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

BASE = "5f3e190d7498f94ad6a0635a7e2181822f46b224"
END = 181 * 1440  # 2019-01-01 to 2019-07-01
LEISURE = {"walk", "series", "games", "phone", "sport", "party"}
SPEND = {"relax", "exercise", "socialize"}
HOME = Path(__file__).resolve().parent
ROOT = HOME.parents[2]


class Invalid(ValueError):
    pass


def require(value, why):
    if not value:
        raise Invalid(why)


def filehash(p):
    with open(p, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def stamp(row, hasher):
    # Keep row boundaries. Byte-sensitive to the actual event JSON, including order.
    hasher.update(json.dumps(row, separators=(",", ":"), ensure_ascii=False).encode() + b"\n")


def scan(path, seed, n, now):
    """Stream a closed synthetic save, not just a renderer export or count."""
    h = hashlib.sha256()
    metrics = dict(resolved=0, refused=0, optional_actions=0, optional_minutes=0,
                   paid_days=0, payroll_minor=0, ordinary_study_months=0, scheduled_after_endpoint=0)
    witnesses = {}
    sample = {}
    header = None
    last = 0
    born = set()
    with contextlib.closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("pragma query_only=on")
        require(db.execute("pragma quick_check").fetchall() == [("ok",)], "damaged sqlite")
        require(db.execute("select value from meta where key='now'").fetchone() == (str(now),), "wrong clock")
        for seq, t, k, who, raw in db.execute("select seq,t,kind,subject,payload from events order by seq"):
            e = json.loads(raw)
            require(seq == last + 1 and 0 <= t <= 4197598560 and e.get("type") == k, f"invalid journal envelope at {seq}")
            # SavedReplay accepts resolved steps scheduled after the visible clock. Count
            # them separately; never include them in activity measured by the endpoint.
            require(t <= now or k == "action_resolved", f"future non-action at {seq}")
            last = seq
            stamp([seq,t,k,who,raw], h)
            if t > now:
                require(who == e["id"] and isinstance(e["actions"],list) and all(
                    type(a["ok"]) is bool and type(a["minutes"]) is int and a["minutes"] >= 0
                    for a in e["actions"]), "invalid scheduled action")
                metrics["scheduled_after_endpoint"] += 1
                witnesses.setdefault("scheduled", [seq,t,who])
                continue
            if k == "world_created":
                require(seq == 1 and e["seed"] == seed and e["residents"] == n and
                        e["pack"] == "kyiv-2019" and t == e["start"] == 0, "wrong world")
                header = e["pack_hash"]
            elif k == "born" and t == 0:
                require(who == e["id"] and who not in born and not e.get("real", False), "invalid founding roster")
                born.add(who)
            elif k == "action_resolved":
                require(who == e["id"], "action actor mismatch")
                for i, a in enumerate(e["actions"]):
                    require(type(a["ok"]) == bool and type(a["minutes"]) == int and a["minutes"] >= 0, "invalid action")
                    metrics["resolved"] += 1
                    metrics["refused"] += not a["ok"]
                    p = a["primitive"]
                    opt = ((p["kind"] == "leisure" and p.get("activity") in LEISURE) or
                           (p["kind"] == "spend_time" and p.get("activity") in SPEND))
                    if opt and a["ok"] and a["minutes"] > 0:
                        metrics["optional_actions"] += 1
                        metrics["optional_minutes"] += a["minutes"]
                        witnesses.setdefault("optional", [seq,t,who,i,p["activity"],a["minutes"]])
                    if not a["ok"]:
                        witnesses.setdefault("refused", [seq,t,who,i,p["kind"]])
            elif k == "payday":
                require(who == e["id"], "payday actor mismatch")
                metrics["paid_days"] += 1
                metrics["payroll_minor"] += e["amount_minor"]
                witnesses.setdefault("payday", [seq,t,who,e["amount_minor"]])
            elif k == "study_monthly":
                metrics["ordinary_study_months"] += 1
            if k in {"study_monthly","work_monthly","payday","living_costs"}:
                # Bounded, anonymous and explicitly NOT proof of the requested full stories.
                if k not in sample:
                    sample[k] = [seq,t,who]
        require(header is not None and len(born) == n and last >= n + 1, "missing world or roster")
        if now > 0:
            require(metrics["resolved"] > 0, "no resolved actions")
    return dict(journal=h.hexdigest(), events=last, pack_hash=header, now=now, metrics=metrics,
                witnesses=witnesses, ordinary_examples=sample)


def runner(binary, pack, tmp, timeout):
    clean_env = {k:v for k,v in os.environ.items() if not k.startswith(("AIWORLD_", "LLM_"))}
    def run(cmd, db, *args):
        t = time.monotonic()
        with subprocess.Popen([str(binary), cmd, "--pack", str(pack), "--db", str(db), *map(str,args)],
                              cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=clean_env) as p:
            try:
                while True:
                    try:
                        stdout, stderr = p.communicate(timeout=1)
                        break
                    except subprocess.TimeoutExpired:
                        if time.monotonic()-t > timeout:
                            raise Invalid(f"{cmd} exceeded {timeout}s")
                        if shutil.disk_usage(tmp).free < 384*1024**2:
                            raise Invalid("free space below 384 MiB; partial pair not accepted")
            except BaseException:
                p.kill(); p.communicate()
                raise
            if p.returncode:
                raise Invalid(f"{cmd} exited {p.returncode}: {stderr[-400:]}")
            return stdout, round((time.monotonic()-t)*1000)
    return run


def settled(path):
    wal = Path(str(path)+"-wal")
    return not wal.exists() or wal.stat().st_size == 0


def fork_copy(src, dst):
    # Only our fresh, closed CLI saves. Abort on outstanding WAL rather than dropping it.
    require(settled(src), "uncheckpointed save")
    shutil.copyfile(src,dst)
    require(filehash(src) == filehash(dst), "start file not identical")


def pair(binary, second, pack, parent, seed, n, end=END, timeout=1200, distort=False):
    with tempfile.TemporaryDirectory(dir=parent, prefix="halfyear139-") as td:
        tmp = Path(td)
        db0 = tmp/"start.sqlite"
        first_run = runner(binary, pack, tmp, timeout)
        first_run("new",db0,"--seed",seed,"--residents",n)
        origin = scan(db0, seed, n, 0)
        results = []
        for side, exe in enumerate((binary,second)):
            db = tmp/f"side{side}.sqlite"
            fork_copy(db0,db)
            run = runner(exe,pack,tmp,timeout)
            _, ms = run("run",db,"--days",end//1440,"--mind","mock","--parallel",0)
            before = scan(db,seed,n,end)
            out, reopen_ms = run("report",db,"--sample",0)
            state = re.search(r"Слепок состояния: ([0-9a-f]{16})",out)
            require(state and before == scan(db,seed,n,end), "report mutated save or no native state")
            require(settled(db), "save still open")
            results.append(dict(**before, native_state=state.group(1), run_ms=ms,
                                reopen_ms=reopen_ms, save_bytes=db.stat().st_size))
            if distort and side == 1:
                # Valid SQLite, valid event JSON, same count and timestamps; only one field changed.
                with contextlib.closing(sqlite3.connect(db)) as c:
                    seq,raw = c.execute("select seq,payload from events where kind='reflected' order by seq limit 1").fetchone()
                    e = json.loads(raw); e["thought"] += " [synthetic negative control]"
                    c.execute("update events set payload=? where seq=?", (json.dumps(e,ensure_ascii=False),seq))
                    c.commit()
                broken = scan(db,seed,n,end)
                require(broken["events"] == before["events"] and broken["journal"] != before["journal"],
                        "negative control not detected")
                probe = dict(altered_seq=seq, detected=True, journal=broken["journal"])
            db.unlink()  # our own transient synthetic copy, never retained after a side
        same = all(results[0][k] == results[1][k] for k in ("journal","native_state","metrics","now","events"))
        return dict(seed=seed,residents=n,initial_journal=origin["journal"],same_history=same,sides=results,
                    mutation=probe if distort else None)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--binary", type=Path)
    ap.add_argument("--second", type=Path, help="contrast only; not an approved combined candidate")
    ap.add_argument("--pack", type=Path, default=ROOT/"data/world/kyiv-2019")
    ap.add_argument("--scratch",type=Path)
    ap.add_argument("--pair",type=int,choices=range(1,13),default=1)
    ap.add_argument("--holdout",action="store_true")
    ap.add_argument("--quick",action="store_true",help="14 days; NOT a half-year")
    ap.add_argument("--mutation",action="store_true")
    ap.add_argument("--require-halfyear",action="store_true",
                    help="current manifest has no accepted six-month candidate: exit 2")
    args = ap.parse_args()
    if args.require_halfyear:
        m = json.loads((HOME/"manifest.json").read_text())
        blockers = [f"month {n}: not accepted" for n in m["unaccepted_months"]]
        if m.get("accepted_joint_sha") is None:
            blockers.append("no accepted Jan-Jun runtime SHA")
        blockers += ["no accepted common client or autonomous cross-module provenance"]
        print(json.dumps(dict(accepted=False,scope="release gate",blockers=blockers),ensure_ascii=False))
        return 2
    if args.binary is None:
        ap.error("--binary is required to run a native pair")
    binary = args.binary.resolve()
    second = (args.second or args.binary).resolve()
    hashes = [filehash(x) for x in (binary,second)]
    seed = 139000 + args.pair + (10000 if args.holdout else 0)
    n = 500 if args.pair == 12 else 8
    result = pair(binary,second,args.pack.resolve(),args.scratch,seed,n,
                  end=(14*1440 if args.quick else END),distort=args.mutation)
    print(json.dumps(dict(scope="native-identical-control" if hashes[0]==hashes[1] else "native-contrast",
                          binary_sha256=hashes, halfyear_accepted=False, **result),ensure_ascii=False))
    return int(hashes[0] == hashes[1] and not result["same_history"])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Invalid, OSError, sqlite3.Error, KeyError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"BLOCKED: {exc}",file=sys.stderr)
        sys.exit(2)
