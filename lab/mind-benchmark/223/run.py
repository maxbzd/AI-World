"""Local game-core runner. Input must be synthetic, closed and pinned by the caller."""
import argparse, contextlib, hashlib, json, os, resource, shutil, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path
BASE="ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3"
SCHEMA="213b0c311d43d9e4e118c4194d90b493cf4de68e"
SELECT="SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"
def need(ok, why):
    if not ok: raise ValueError(why)
def enc(x): return json.dumps(x,ensure_ascii=False,separators=(",",":"),sort_keys=True,allow_nan=False).encode()
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1048576),b''):h.update(b)
    return h.hexdigest()
@contextlib.contextmanager
def read(p):
    need(not Path(str(p)+'-wal').exists() or Path(str(p)+'-wal').stat().st_size==0,"uncheckpointed immutable read")
    db=sqlite3.connect(p.resolve().as_uri()+"?mode=ro&immutable=1",uri=True)
    try:yield db
    finally:db.close()
def clone(src,dst,pin):
    need(src.is_file() and not src.is_symlink() and not dst.exists() and not dst.is_symlink(),"expected regular closed source and fresh destination")
    need(not any(Path(str(src)+s).exists() for s in ('-wal','-shm','-journal')),"source is not quiescent")
    need(sha(src)==pin,"source hash")
    with src.open("rb") as reader, dst.open("xb") as writer:shutil.copyfileobj(reader,writer)
    need(sha(dst)==pin and sha(src)==pin,"copy hash")
def journal(p):
    h=hashlib.sha256()
    with read(p) as db:
        n=0; backwards=0; prev=None
        for row in db.execute(SELECT):
            n+=1;need(row[0]==n,"event gap")
            backwards+=int(prev is not None and row[1]<prev);prev=row[1]
            h.update(enc(row)+b'\n')
        need(n and n==db.execute("SELECT seq FROM sqlite_sequence WHERE name='events'").fetchone()[0],"missing event tail")
        return {"events":n,"sha256":h.hexdigest(),"now":int(db.execute("SELECT value FROM meta WHERE key='now'").fetchone()[0]),"out_of_time_order":backwards,"cache":db.execute("SELECT count(*) FROM llm_calls").fetchone()[0]}
def delta(a,b,skip_god=False):
    import itertools
    with read(a) as da,read(b) as db:
        # Ignore only the one explicitly marked follow operation for a secondary diagnostic.
        def rows(c,allow_marker):
            skipped=False
            for row in c.execute(SELECT):
                if allow_marker and not skipped and row[1:4]==(0,"god",None):
                    marker={"type":"god","targets":[1],"ops":[{"op":"observe","enabled":True}],"note":""}
                    if enc(json.loads(row[4]))==enc(marker):
                        skipped=True
                        continue
                yield row
        for i,(x,y) in enumerate(itertools.zip_longest(rows(da,False),rows(db,skip_god)),1):
            if x is None or y is None or (x[1:] if skip_god else x)!=(y[1:] if skip_god else y):
                def short(r):
                    return None if r is None else {"seq":r[0],"t":r[1],"kind":r[2],"subject":r[3],"row_sha256":hashlib.sha256(enc(r)).hexdigest()}
                return {"index":i,"left":short(x),"right":short(y)}
        return None
def seal_cache(dst,src):
    # Read only recorded synthetic answer rows; no other state crosses the fork.
    with read(src) as s, contextlib.closing(sqlite3.connect(dst)) as d:
        with d:
            for r in s.execute("SELECT key,kind,model,request,response FROM llm_calls ORDER BY key"):
                old=d.execute("SELECT key,kind,model,request,response FROM llm_calls WHERE key=?",(r[0],)).fetchone()
                if old:need(old==r,"cache collision")
                else:d.execute("INSERT INTO llm_calls VALUES(?,?,?,?,?)",r)
def invoke(bin,pack,db,op,count,seed,days,fail=None):
    t=time.monotonic()
    p=subprocess.run([str(bin),str(pack),str(db),op,str(count),str(seed),str(days)],capture_output=True,text=True,timeout=120)
    if fail is not None:
        need(p.returncode!=0 and fail in p.stderr,"negative control: "+op+" wrong reason: "+p.stderr[:150]);return True
    need(p.returncode==0,"driver "+op+" exit "+str(p.returncode)+": "+p.stderr[:220])
    v=json.loads(p.stdout);v['elapsed_ms']=round((time.monotonic()-t)*1000);return v
def rows(out,name,xs):
    (out/name).write_bytes(b''.join(enc(x)+b'\n' for x in xs))
def check_snapshot(state,log,expected):
    need(state['now']==log['now']==expected,"logical clock")
def equal(a,b,ja,jb):
    need((a["now"],a["state"],ja["sha256"],ja["events"])==(b["now"],b["state"],jb["sha256"],jb["events"]),"pair disagreed")
def experiment(folder,origin,pin,bin,pack,seed,n,days,controls):
    """origin is never opened writable. New children only, same before/context across arms."""
    folder.mkdir();root=origin;uid="s"+str(seed);logs=[];worlds=[];ctl={}
    def call(p,action,d=0,fail=None):return invoke(bin,pack,p,action,n,seed,d,fail)
    def copy(k):
        p=folder/(k+".db");clone(root,p,pin);return p
    def save(key,p,st,j,reason,begin,div=None,parent=None,base_state=None):
        snap=st["state"]; before=base_state or begin['state']; parent=parent or (uid if key else None)
        rec={"world_id":uid+key,"parent_id":parent,"engine_sha":BASE,"random_streams":["seed="+str(seed),"single game RNG; deterministic mock+cache; no stochastic model"],"intervention":reason,"before":before,"after":snap,"event_refs":[f"{uid+key}:seq:1",f"{uid+key}:seq:{j['events']}"],"horizon":str(st['now']-begin['now'])+" sim minutes","resources":[f"elapsed_ms={st['elapsed_ms']}",f"db_bytes={p.stat().st_size}",f"fresh_rule_calls={st['calls']}",f"dossier_reads={st['dossier_reads']}","cpu; no remote calls"]}
        worlds.append(rec)
        logs.append({"world_id":uid+key,**j,"core":st,"first_divergence":div})
    tmp=copy("validate");begin=call(tmp,"state");js=journal(tmp);check_snapshot(begin,js,begin['now']);save("",tmp,begin,js,"untreated source snapshot",begin);tmp.unlink();need(begin["game_seed"]==seed and begin["people"]==n,"source seed or population does not match plan")
    if controls:
        z=copy("miss");call(z,"replay",min(3,days),"replay miss");ctl["empty_cache_refused_before_fresh_run"]=True;z.unlink()
        z=copy("badclock")
        with contextlib.closing(sqlite3.connect(z)) as c:
            with c:c.execute("UPDATE meta SET value='NaN' WHERE key='now'")
        call(z,"state",0,"Повреждена дата");ctl["bad_clock_refused"]=True;z.unlink()
        z=copy("badorder")
        with contextlib.closing(sqlite3.connect(z)) as c:
            with c:c.execute("DELETE FROM events WHERE seq=2")
        call(z,"state",0,"Разрыв журнала");ctl["sequence_gap_refused"]=True;z.unlink()
    base=copy("baseline");sb=call(base,"record",days);jb=journal(base);end=begin['now']+1440*days;check_snapshot(sb,jb,end)
    need(sb["calls"]>0 and jb["cache"]>0,"no new recorded rules");save("-base",base,sb,jb,"rules recorded with unchanged request/response",begin)
    for arm in ("replay","observe","resume"):
        q=copy(arm);seal_cache(q,base)
        if arm=="resume":
            d=max(1,days//2);part=call(q,"replay",d);mid=journal(q);check_snapshot(part,mid,begin['now']+d*1440)
            if controls:
                # Abrupt process death while a new transaction is open, after a genuine core checkpoint.
                fault="import os,sqlite3,sys;c=sqlite3.connect(sys.argv[1]);c.execute('BEGIN IMMEDIATE');c.execute(\"UPDATE meta SET value='999' WHERE key='now'\");os._exit(73)"
                p=subprocess.run([sys.executable,"-c",fault,str(q)],timeout=15)
                need(p.returncode==73,"fault not injected");reopened=call(q,"state");equal(part,reopened,mid,journal(q));ctl["midtransaction_exit73_rolled_back"]=True
            st=call(q,"replay",days-d);st["elapsed_ms"]+=part["elapsed_ms"];need(part['calls']==0,"resumed by inference")
        else:st=call(q,arm,days)
        need(st['calls']==0 and st['dossier_reads']==(days if arm=='observe' else 0),"fresh call or wrong read count")
        jq=journal(q);check_snapshot(st,jq,end);diff=delta(base,q);need(diff is None,"divergence "+str(diff));equal(sb,st,jb,jq)
        save("-"+arm,q,st,jq,arm+"; fixed recorded answers",begin,diff)
        q.unlink()
    if controls:
        q=copy("wrongcache");seal_cache(q,base)
        with contextlib.closing(sqlite3.connect(q)) as c:
            with c:c.execute("UPDATE llm_calls SET request='{}'")
        call(q,"replay",days,"collision");ctl['wrong_cached_request_refused']=True;q.unlink()
        # A UI favourite really emits a God event. Do not silently drop this or equate it with a read.
        q=copy("follow");seal_cache(q,base);st=call(q,"follow",days);jq=journal(q);check_snapshot(st,jq,end);diff=delta(base,q)
        need(diff is not None and diff["right"]["kind"]=="god" and st['focus_observed'] is True,"subscription write absent")
        need(st["dossier_reads"]==days and st["calls"]==0,"watched branch not pure replay");save("-follow",q,st,jq,"favourite ON, daily real core dossier, recorded replay",begin,diff)
        ctl["follow_difference_excluding_only_observe_row"]=delta(base,q,True);q.unlink()
        # District employer shock: intervene on a branch from the finishing state, not on a
        # filtered successful world. If no qualifying employer exists, explicitly report null.
        q=folder/"close.db";clone(base,q,sha(base));st=call(q,"close",7);jc=journal(q);check_snapshot(st,jc,end+7*1440)
        sibling=folder/"no-close.db";clone(base,sibling,sha(base));sc=call(sibling,"record",7);jsib=journal(sibling);check_snapshot(sc,jsib,end+7*1440)
        save("-no-close",sibling,sc,jsib,"unmodified +7 days",sb,parent=uid+"-base")
        save("-close",q,st,jc,"owner closes largest staffed synthetic employer when present; +7 days",sb,delta(sibling,q),parent=uid+"-base")
        q.unlink();sibling.unlink()
    q=copy("housing");st=call(q,"housing",days);jq=journal(q);check_snapshot(st,jq,end);diff=delta(base,q)
    need(diff and diff["right"]["kind"]=="god","missed intervention");save("-housing",q,st,jq,"toggle resident 1 home ownership (explicit game operation, not a booking)",begin,diff)
    q.unlink();base.unlink();need(sha(root)==pin,"source mutated")
    return worlds,logs,{"seed":seed,"source_sha256_pre":pin,"source_sha256_post":sha(root),**ctl}
def main():
    cli=argparse.ArgumentParser();cli.add_argument("driver",type=Path);cli.add_argument("pack",type=Path);cli.add_argument("out",type=Path);cli.add_argument("--smoke",action="store_true")
    cli.add_argument("--population",type=int,default=100);cli.add_argument("--days",type=int,default=30)
    cli.add_argument("--source",type=Path,help="quiescent synthetic *.db only");cli.add_argument("--source-sha");cli.add_argument("--seed",type=int,default=223001);args=cli.parse_args()
    need(bool(args.source)==bool(args.source_sha),"source and independent SHA must be paired")
    need(not args.out.exists(),"fresh output only");args.out.mkdir(parents=True);w=[];j=[];c=[];t=time.monotonic()
    sets=[(223000,8,4)] if args.smoke else [(223001+i,100,30) for i in range(8)]
    if args.source:sets=[(args.seed,args.population,args.days)];need(3<=args.days<=30,"3..30 days for source")
    for idx,(seed,n,d) in enumerate(sets):
        with tempfile.TemporaryDirectory(prefix='world223-') as tmp:
            space=shutil.disk_usage(tmp).free;need(space>950*1024**2,"free space below budget");need(time.monotonic()-t<900,"wave time budget")
            p=Path(tmp);src=args.source or p/"source.db"
            if not args.source:invoke(args.driver,args.pack,src,"new",n,seed,0)
            world,journal_,checks=experiment(p/"arms",src,args.source_sha or sha(src),args.driver,args.pack,seed,n,d,idx==0)
            w.extend(world);j.extend(journal_);c.append(checks);print(seed,len(world),flush=True)
            rows(args.out,"worlds.jsonl",w);rows(args.out,"journal.jsonl",j);rows(args.out,"controls.jsonl",c)
    (args.out/"resources.json").write_bytes(enc({"seconds":round(time.monotonic()-t,3),"max_child_rss_KiB":resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,"peak_runner_rss_KiB":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,"nworlds":len(sets),"external_requests":0})+b'\n')
if __name__=="__main__": main()
