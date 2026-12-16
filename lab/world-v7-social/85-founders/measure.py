"""Paired checks of actual SQLite world journals. No network or authoring UI."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile

LAB = Path(__file__).resolve().parent
DAY = 1440
HORIZON = 365 * DAY
SETS = {"pilot": range(85001,85004), "holdout": range(85101,85113), "fresh": range(85201,85204)}
USAGE = {"read","write","reserve","offer","book"}

def run(binary, db, *args):
    return json.loads(subprocess.check_output([str(binary),str(db),*map(str,args)],text=True))

def rows(db):
    with sqlite3.connect(f"file:{db}?mode=ro",uri=True) as c:
        return c.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq").fetchall()

def digest(events):
    return hashlib.sha256(json.dumps(events,ensure_ascii=False).encode()).hexdigest()

def action_totals(events):
    totals=Counter()
    for _,_,k,_,raw in events:
        if k=="action_resolved":
            for a in json.loads(raw)["actions"]:
                if not a["ok"]:
                    continue
                p=a["primitive"]
                totals["r6_minutes"]+=a["minutes"]
                if p["kind"]=="meet":
                    totals["meet_attended"]+=int(any(r==p["who"] for r,_ in a["effects"]))
                if p["kind"] in ("spend_time","leisure") and p.get("activity") in ("sleep","relax"):
                    totals["rest_minutes"]+=a["minutes"]
        if k=="effects":
            e=json.loads(raw)
            # Only the host determines the number of meetings.
            for who,d in e["effects"]:
                if who==e["id"] and d["type"]=="life" and d["record"]["change"]=="calendar":
                    totals["calendar_attended"]+=int(d["record"]["attended"])
    return totals

def summarize(out,events):
    assert out["events"]==len(events)
    born=[raw for _,t,k,_,raw in events if k=="born" and t==0]
    assert len(born)==20
    c=action_totals(events)
    c.update(events=len(events))
    teams=defaultdict(set)
    offers=set()
    founders={}
    users=defaultdict(list)
    initially_used=set()
    live=set()
    reads=set()
    used_apps=set()
    wrote=set()
    actors=set()
    keys=set()
    budgets=Counter()
    for seq,t,k,subject,raw in events:
        if k!="product85":
            continue
        assert subject is None
        rec=json.loads(raw)["record"]
        q=rec["request"]
        a,actor,cmd=q["target_id"],rec["actor"],q["kind"]
        fields=q.get("payload",{})
        c[cmd]+=1
        c["cost_minutes"]+=rec["cost_minutes"]
        c["cost_minor"]+=rec["amount_minor"]
        budgets[actor,t//DAY]+=rec["cost_minutes"]
        assert budgets[actor,t//DAY]<=360
        assert q["expected_revision"]==seq-1 and q["request_id"] not in keys
        keys.add(q["request_id"])
        if cmd in ("found","defer"):
            signals=[events[n-1] for n in rec["observations"]]
            assert len({s[1]//DAY for s in signals})>=2
            assert all(s[0]<seq and t-91*DAY<=s[1]<t for s in signals)
            c["repeat_decisions"]+=1
        if cmd=="found":
            assert a not in founders
            founders[a]=actor
            c["competing_builds"]+=int(bool(rec["alternatives"]))
            c["sponsored"]+=int(fields["business_id"] is not None)
            c["root_"+fields["rules"]["capabilities"][0]]+=1
        if cmd=="invite" and fields["team"]:
            offers.add((a,fields["resident"]))
        if cmd in ("join","decline") and (a,actor) in offers:
            offers.remove((a,actor))
            if cmd=="join":
                c["partners"]+=1
                teams[a].add(actor)
        if cmd=="leave":
            teams[a].discard(actor)
        if cmd=="release":
            assert a in used_apps
            live.add(a)
        if cmd=="close" and a in live:
            c["closed_after_release"]+=1
        if cmd in USAGE and actor!=founders[a] and actor not in teams[a]:
            c["external_actions"]+=1
            used_apps.add(a)
            actors.add(actor)
            users[a,actor].append(t)
            if actor<=20:
                initially_used.add(actor)
            if cmd=="read":
                reads.add(actor)
            else:
                wrote.add(actor)
            if a in live:
                c["external_live"]+=1
    for days in (7,30):
        observed=[ts for ts in users.values() if ts[0]<=HORIZON-days*DAY]
        c[f"risk_{days}"]=len(observed)
        c[f"returned_{days}"]=sum(ts[-1]-ts[0]>=days*DAY for ts in observed)
    c["untested"]=len(founders)-len(used_apps)
    c["external_unique"]=len(actors)
    c["no_external_use_initial"]=20-len(initially_used)
    c["reader_only"]=len(reads-wrote)
    c["apps_live_at_end"]=sum(a["status"]=="live" for a in out["apps"])
    return dict(seed=out["seed"],mode=out["mode"],roster=digest(born),sha256=digest(events),metrics=dict(sorted(c.items())))

def trace(events):
    lines=[]
    for seq,t,k,_,raw in events:
        if k=="product85":
            r=json.loads(raw)["record"]
            q=r["request"]
            fields=q.get("payload",{})
            fields={key:val for key,val in fields.items() if key not in ("text","purpose")}
            lines.append([seq,t,r["actor"],q["target_id"],q["kind"],fields,r["observations"],r["alternatives"],r["cost_minutes"],r["amount_minor"]])
        if k=="effects":
            e=json.loads(raw)
            for u,d in e["effects"]:
                if u==e["id"] and d["type"]=="life" and d["record"]["change"]=="calendar" and "совместное занятие" in d["record"]["note"]:
                    lines.append([seq,t,u,"R6","meeting",d["record"]["attended"]])
    return lines

def observe(binary,group,path,split=False,reference=None):
    records=[]
    series={mode:Counter() for mode in ("off","parallel","reuse")}
    path=Path(path)
    for seed in SETS[group]:
        rosters=set()
        for mode in series:
            with tempfile.TemporaryDirectory() as tmp:
                db=Path(tmp)/"world.db"
                out=run(binary,db,mode,seed,*(["split"] if split else []))
                events=rows(db)
                record=summarize(out,events)
                rosters.add(record["roster"])
                if group=="holdout" and mode=="reuse" and seed==85101:
                    log=trace(events)
                    apps=[x[3] for x in log if x[4]=="release"]
                    app=apps[0] if apps else 1000000
                    sample=[x for x in log if x[3]==app or x[4]=="meeting"]
                    path.with_suffix(".trace.json").write_text(json.dumps(sample,indent=2,ensure_ascii=False)+"\n")
                records.append(record)
                series[mode].update(record["metrics"])
        assert len(rosters)==1
        print(seed,*(r["metrics"].get("found",0) for r in records[-3:]),flush=True)
    result=dict(totals={k:dict(sorted(v.items())) for k,v in series.items()},records=records)
    path.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n")
    if reference:
        expected=json.loads(Path(reference).read_text())
        if expected!=result:
            bad=[(r["seed"],r["mode"]) for r,e in zip(records,expected["records"]) if r!=e]
            raise AssertionError(f"journal mismatch: {bad}")
        print("All journal digests, initial rosters and metrics match:",len(records))

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("binary")
    p.add_argument("group",choices=SETS)
    p.add_argument("out")
    p.add_argument("--split",action="store_true")
    p.add_argument("--compare")
    a=p.parse_args()
    observe(a.binary,a.group,a.out,a.split,a.compare)

