"""Secondary analysis of the archived *diagnostic* observations, including negative gates.
Never re-label queued work as a completed arm. CLI expects one JSON record per run."""
import collections,json,statistics,sys
from pathlib import Path
from audit import assemble,YEAR,envelope,need,authentic

def statistics3(values):
    return [min(values), statistics.median(values), max(values)] if values else None

def report(paths):
    rows=[]
    for p in paths:
        r=json.loads(p.read_text())
        name=f"{r['seed']}{r['arm']}{'split' if r['split'] else ''}.json"
        need(p.name==name,"filename does not identify this run")
        rows.append(envelope(r))
        authentic(r,include_time=True)  # published resource statistics require the original elapsed measurement
    overall=assemble(rows)
    groups=collections.defaultdict(dict)
    for x in rows:groups[(x["seed"],x["days"],x["split"])][x["arm"]]=x
    annual=[groups[s,365,False] for s in YEAR if set(groups.get((s,365,False),{}))==set("ABC")]
    overall["annual_observed_only"]={}
    for arm in "ABC":
        obs=[g[arm] for g in annual]
        overall["annual_observed_only"][arm]=dict(worlds=len(obs),strict_passes=sum(x["strict_gate"]["passed"] for x in obs),
                posts=statistics3([x["observed"]["posts"] for x in obs]),starts=sum(x["observed"]["starts"] for x in obs),
                ready=sum(x["observed"]["ready"] for x in obs),purchases=sum(x["observed"]["purchases"] for x in obs),
                worlds_with_live_catalog_apps=sum(x["shelf"]["live"]>0 for x in obs),founding_minutes=sum(x["observed"]["founding_minutes"] for x in obs),
                reorders=sum(x["reorders"] for x in obs),records_beyond_horizon=sum(x["beyond_horizon"] for x in obs),
                initial_never_posters_total=sum(x["initial_never_posters"]["n"] for x in obs),
                never_poster_paydays_minor=sum(x["initial_never_posters"]["salary_minor"] for x in obs),
                never_poster_living_minor=sum(x["initial_never_posters"]["living_minor"] for x in obs),
                sqlite_bytes=statistics3([x["db_bytes"] for x in obs]),elapsed_s=statistics3([x["elapsed_s"] for x in obs]))
    first=groups.get((179303,365,False),{});second=groups.get((179303,365,True),{})
    overall["holdout_reopen"]={}
    for arm in "ABC":
        if arm not in first or arm not in second:continue
        x,y=first[arm],second[arm];fields=sorted((set(x)|set(y))-{"elapsed_s","split"})
        overall["holdout_reopen"][arm]=dict(matched=all(x[k]==y[k] for k in fields),unequal=[k for k in fields if x[k]!=y[k]],strict=x["strict_gate"])
    overall["seed_level"]=[dict(seed=v["A"]["seed"],rows={k:sum(v[k]["event_counts"].values()) for k in "ABC"},
        applications=[v[k]["observed"]["starts"] for k in "ABC"],published=[v[k]["observed"]["ready"] for k in "ABC"],posts=[v[k]["observed"]["posts"] for k in "ABC"],
        identical_B_C=all(v["B"][k]==v["C"][k] for k in ("journal","receipts","native_state")),
        story=v["B"]["story"]) for v in annual]
    overall["long"]={arm:dict(observed=x["observed"],journal=x["journal"],minutes=x["minutes"],native_state=x["native_state"],
        reorders=x["reorders"],beyond_horizon=x["beyond_horizon"],strict=x["strict_gate"]) for arm,x in groups.get((179210,1095,False),{}).items()}
    return overall
if __name__=="__main__":
    print(json.dumps(report([Path(p) for p in sys.argv[1:]]),indent=2,ensure_ascii=False))
