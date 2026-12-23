"""Diagnostic only: preserve the strict observer verdict AND an independent native replay.
Never produces acceptance of a run that the pre-existing run.py/observe.py rejected.
Writes one append-only artificial-world record. No path to an existing save."""
import argparse, collections, hashlib, json, re, sqlite3, subprocess, tempfile, time
from contextlib import closing
from pathlib import Path
from observe import observe, need, file_digest
from run import shell, shelf, PROFILES, MEASURED


def diagnostic(game,pack,seed,days,arm,split=False):
    mode,on=PROFILES[arm]
    need(file_digest(game)==MEASURED,"host does not match the pre-registered binary")
    with tempfile.TemporaryDirectory(prefix="negative179-") as temp:
        db=Path(temp)/"isolated.db";start=time.monotonic()
        shell(game,"new","--db",db,"--catalog",mode,"--pack",pack,"--residents",12,"--seed",seed)
        gen=observe(db,seed,0); initial=shelf(game,db,pack,mode)
        done=0
        while done<days:
            step=min(days-done,182 if split and done==0 else 365)
            shell(game,"run","--db",db,"--days",step,"--mind","mock","--parallel",0,"--pack",pack,*(["--founding"] if on else []))
            done+=step
        try: checked=observe(db,seed,days);gate={"passed":True,"observer":checked}
        except (ValueError,KeyError,sqlite3.Error) as exc:gate={"passed":False,"reason":str(exc)}
        report=shell(game,"report","--db",db,"--sample",0,"--pack",pack)
        rows=re.findall(r"^  (\S+)\s+(\d+)\s*$",report,re.MULTILINE)
        kinds={k:int(v) for k,v in rows}
        digest=hashlib.sha256(); receipts=hashlib.sha256()
        state=re.search(r"Слепок состояния: ([a-f0-9]{16})",report)
        with closing(sqlite3.connect(db.as_uri()+"?mode=ro&immutable=1",uri=True)) as c:
            need(c.execute("pragma integrity_check").fetchall()==[("ok",)],"db integrity")
            need(kinds==dict(c.execute("select kind,count(*) from events group by kind")) and len(kinds)==len(rows) and state,"report did not replay all kinds")
            n=int(c.execute("select value from meta where key='now'").fetchone()[0])
            observed={"posts":0,"action_minutes":0,"creator_income_minor":0,"salary_minor":0,"living_costs_minor":0,"starts":0,"ready":0,"closed":0,"purchases":0,"founding_minutes":0}
            peek=None;reorders=0;past_horizon=0;preceding=None
            people=set();authors=set();deaths=set();salary=collections.Counter();costs=collections.Counter()
            fallback_post=None; chain=None; origins={}; work={}
            for row in c.execute("select seq,t,kind,subject,payload from events order by seq"):
                seq,at,k,who,raw=row;e=json.loads(raw)
                digest.update(json.dumps(row,ensure_ascii=False,separators=(",",":")).encode()+b"\n")
                if preceding and at<preceding["minute"]:
                    reorders+=1
                    if peek is None:peek=[preceding,dict(seq=seq,minute=at,kind=k,actor=who)]
                preceding=dict(seq=seq,minute=at,kind=k,actor=who)
                past_horizon+=int(at>n)
                if seq<=13 and k=="born":people.add(e["id"])
                if k=="died":deaths.add(e["id"])
                if k=="payday":salary[e["id"]]+=e["amount_minor"];observed["salary_minor"]+=e["amount_minor"]
                if k=="living_costs":costs[e["id"]]+=e["amount_minor"];observed["living_costs_minor"]+=e["amount_minor"]
                if k=="creator_income":observed["creator_income_minor"]+=e["amount_minor"]
                if k=="action_resolved":
                    for a in e["actions"]:
                        if a["ok"]:
                            observed["action_minutes"]+=a["minutes"]
                            for who,eff in a["effects"]:
                                if eff["type"]=="post":
                                    observed["posts"]+=1;authors.add(who)
                                    if fallback_post is None:fallback_post=dict(type="first_post",seq=seq,minute=at,actor=who)
            has=c.execute("select 1 from sqlite_schema where type='table' and name='founding_150_data'").fetchone()
            if has:
                for rec in c.execute("select d.seq,d.request,d.product,d.op,e.t,e.subject from founding_150_data d join events e using(seq) order by d.seq"):
                    seq,req,product,raw,at,who=rec;op=json.loads(raw)["kind"]
                    receipts.update(json.dumps(rec,ensure_ascii=False,separators=(",",":")).encode()+b"\n")
                    observed["founding_minutes"]+={"career":0,"start":15,"work":30,"ready":10}.get(op,2)
                    if op=="start":observed["starts"]+=1;origins[seq]=who
                    if op=="work":work.setdefault((product,who),seq)
                    if op=="ready":
                        observed["ready"]+=1
                        if chain is None and product in origins and (product,who) in work:
                            chain=dict(type="linked_ready",origin_seq=product,origin_actor=origins[product],work_seq=work[product,who],seq=seq,minute=at,actor=who)
                    if op=="close":observed["closed"]+=1
                    if op=="buy":observed["purchases"]+=1
            need(len(people)==12 and n==days*1440,"incorrect duration or cohort")
        quiet=people-authors
        return dict(schema=1,seed=seed,arm=arm,days=days,split=split,minutes=n,game_sha256=MEASURED,
            initial=gen["initial_sha256"],shelf=initial,end_shelf=shelf(game,db,pack,mode),native_replay=True,strict_gate=gate,
            earliest_disorder=peek,reorders=reorders,beyond_horizon=past_horizon,native_state=state.group(1),event_counts=kinds,
            journal=digest.hexdigest(),receipts=receipts.hexdigest(),observed=observed,story=chain or fallback_post,
            accountless=None,initial_never_posters=dict(n=len(quiet),survived=len(quiet-deaths),salary_minor=sum(salary[i] for i in quiet),living_minor=sum(costs[i] for i in quiet)),
            elapsed_s=round(time.monotonic()-start,3),db_bytes=db.stat().st_size)

if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__);a.add_argument("--game",type=Path,required=True);a.add_argument("--pack",type=Path,default=Path("data/world/kyiv-2019"))
    a.add_argument("--seed",type=int,required=True);a.add_argument("--days",type=int,required=True);a.add_argument("--arm",choices=PROFILES,required=True);a.add_argument("--split",action="store_true");a.add_argument("--out",type=Path,required=True)
    v=a.parse_args();need(not v.out.exists(),"output exists")
    result=diagnostic(v.game.resolve(strict=True),v.pack.resolve(strict=True),v.seed,v.days,v.arm,v.split)
    with v.out.open("x") as f:json.dump(result,f,ensure_ascii=False);f.write("\n")
