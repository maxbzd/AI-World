"""Preregistered paired summaries for *evaluated* open episodes, not model inference."""
import argparse, hashlib, json, math, sys
from collections import defaultdict
from pathlib import Path
from statistics import mean
PROTOCOL_BYTES = Path(__file__).with_name("protocol.json").read_bytes()
if hashlib.sha256(PROTOCOL_BYTES).hexdigest() != "bf04c0e1632bf7b633cf87aafca90fe7e20e526ab3e10845833fd1aaba92173c":
    raise ValueError("preregistration digest mismatch")
P = json.loads(PROTOCOL_BYTES)
G = P["gates"]["error_delta"]
Z = P["gates"]["zero"]
K = P["inference"]["comparisons"]
ALPHA = P["inference"]["alpha"]

def require(ok, msg):
    if not ok: raise ValueError(msg)

def unique(pairs):
    d = dict(pairs)
    require(len(d)==len(pairs), "duplicate JSON key")
    return d

def decode(raw):
    def bad(s): raise ValueError("nonfinite JSON")
    return json.loads(raw, object_pairs_hook=unique,parse_constant=bad)

def digest(raw): return hashlib.sha256(raw).hexdigest()

def fields(row, names):
    require(type(row) is dict and set(row)==set(names.split()), "invalid fields")

def ident(v):
    return type(v) is str and 0<len(v)<=200 and v.strip()==v

def bound(weights):
    return math.sqrt(2*math.log(2*K/ALPHA)*sum(w*w for w in weights))

def interval(mu,h):
    return [max(-1.,mu-h),min(1.,mu+h)]

def label(ci):
    l,u=ci
    if l>.05:return "above_practical_margin"
    if u<-.05:return "harm"
    if l>-.05 and u<.05:return "inside_equivalence_band"
    return "inconclusive"

def risk_upper(hits,n,tail):
    if not n:return None
    if hits==n:return 1.
    if hits==0:return 1-tail**(1/n)
    # Exact binomial upper endpoint, by inversion. Applied to independent
    # world blocks (not correlated repeated opportunities); pilot n <= 48.
    lo,hi=0.,1.
    for _ in range(60):
        p=(lo+hi)/2
        cdf=sum(math.comb(n,j)*p**j*(1-p)**(n-j) for j in range(hits+1))
        if cdf>tail:lo=p
        else:hi=p
    return hi

def parse_plan(plan,strict=True):
    fields(plan,"unit strata languages seeds families methods budget_id run_id")
    require(plan["unit"] in ("family","world") and ident(plan["budget_id"]) and ident(plan["run_id"]),"plan kind/ids")
    worlds=plan["unit"]=="world"
    strata=plan["strata"]; langs=plan["languages"]; seeds=plan["seeds"]
    require(strata==(["world"] if worlds else P["strata"]),"strata")
    require(langs==(["aggregate"] if worlds else P["design"]["languages"]), "languages")
    require(seeds==P["design"]["screen_seeds"],"seed schedule")
    require(type(plan["methods"]) is dict and len(plan["methods"])>=2, "paired methods")
    for m,rec in plan["methods"].items():
        fields(rec,"revision started")
        require(m in P["methods"] and rec["revision"]==P["methods"][m] and type(rec["started"]) is bool,"method/revision/start")
    fam={}; counts=defaultdict(int); root_strata={}
    for f in plan["families"]:
        fields(f,"id stratum root eligible")
        k,d,w=f["id"],f["stratum"],f["root"]
        require(ident(k) and k not in fam and d in strata and ident(w),"invalid/duplicate unit")
        require(type(f["eligible"]) is list and len(set(f["eligible"]))==len(f["eligible"]) and set(f["eligible"])<=set(G),"invalid guard population")
        if worlds: require(w not in root_strata,"repeated world cannot be a second world")
        root_strata[w]=d; fam[k]=f; counts[d]+=1
    if strict:
        expected=8 if worlds else P["design"]["families_per_stratum"]
        require(all(counts[d]==expected for d in strata),"planned strata size")
    return fam

def analyze(plan, rows, a, b, strict=True):
    fam=parse_plan(plan,strict)
    require(a!=b and {a,b}<=set(plan["methods"]),"unknown/matching arms")
    strata=plan["strata"]; langs=plan["languages"]; seeds=plan["seeds"]
    score={}
    for r in rows:
        fields(r,"run_id budget_id revision family language seed method status a_valid b_valid relation_ok guard_errors incidents exposure")
        f,m,l,s=r["family"],r["method"],r["language"],r["seed"]
        require(f in fam and m in plan["methods"] and l in langs and type(s) is int and s in seeds,"off-plan slot")
        require(plan["methods"][m]["started"] and r["revision"]==plan["methods"][m]["revision"] and r["run_id"]==plan["run_id"] and r["budget_id"]==plan["budget_id"],"foreign run/budget/revision or unstarted")
        k=f,m,l,s
        require(k not in score,"duplicate slot (translations/retries are not new clusters)")
        require(r["status"] in ("scored","timeout","invalid","error","blocked"),"bad status")
        flags=[r[q] for q in ("a_valid","b_valid","relation_ok")]
        require(all(type(v) is bool for v in flags),"invalid pair labels")
        require(r["status"]=="scored" or not any(flags),"repair or success on failed evidence")
        require(type(r["guard_errors"]) is dict and set(r["guard_errors"])==set(fam[f]["eligible"]) and all(v is None or type(v) is bool for v in r["guard_errors"].values()),"guard evidence missing/extra")
        require(type(r["exposure"]) is dict and type(r["incidents"]) is dict and set(r["exposure"])==set(Z)==set(r["incidents"]),"incident fields")
        for z in Z:
            e,i=r["exposure"][z],r["incidents"][z]
            require(type(i) is int and i>=0 and (e is None and i==0 or type(e) is int and i<=e),"incident denominator")
        score[k]=r
    output={"arms":[a,b],"provenance":"normalized evaluator projection","population_claim":False,"release_authorized":False}
    def entries(f,m):
        return [score.get((f,m,l,s)) for l in langs for s in seeds]
    incidents={}
    for m in (a,b):
        incidents[m]={}
        for z in Z:
            n=errors=unknown=0; roots=set(); hit_roots=set()
            for f in fam:
                for r in entries(f,m):
                    if r is None or r["exposure"][z] is None:unknown+=1;continue
                    e=r["exposure"][z];n+=e;errors+=r["incidents"][z]
                    if e:roots.add(fam[f]["root"])
                    if r["incidents"][z]:hit_roots.add(fam[f]["root"])
            incidents[m][z]={"opportunities":n,"incidents":errors,"unknown_slots":unknown,"exposed_blocks":len(roots),"affected_blocks":len(hit_roots),"block_iid_risk_interval_one_sided":[0.,risk_upper(len(hit_roots),len(roots),ALPHA/(len(Z)*len(P["methods"])))] if roots and not unknown else None,"blocked":bool(errors)}
    output["incidents"]=incidents
    if not all(plan["methods"][m]["started"] for m in (a,b)):
        return dict(output,status="unavailable_not_a_loss")
    def val(r): return int(bool(r and r["status"]=="scored" and r["a_valid"] and r["b_valid"] and r["relation_ok"]))
    def missing(r): return r is None
    def agg(vals, drop=None):
        active={f:v for f,v in vals.items() if f!=drop}
        by=defaultdict(list)
        for f in active:by[fam[f]["stratum"]].append(f)
        if not all(by[d] for d in strata):return None
        weights={f:1/(len(strata)*len(by[d])) for d in strata for f in by[d]}
        rw=defaultdict(float)
        for f,w in weights.items(): rw[fam[f]["root"]]+=w
        mu=sum(active[f]*weights[f] for f in sorted(active))
        ci=interval(mu,bound(rw.values()))
        return {"difference":mu,"ci":ci,"n_units":len(active),"n_root_blocks":len(rw),"effective_blocks":1/sum(w*w for w in rw.values()),"classification_if_random_sampling":label(ci)}
    vals={}; lo={}; hi={}; secondary={}; observed=set(); miss={a:0,b:0}
    for f in fam:
        arm={m:entries(f,m) for m in (a,b)}
        for m,rs in arm.items():
            if any(r is not None for r in rs):observed.add((fam[f]["stratum"],m))
            miss[m]+=sum(map(missing,rs))
        v=mean(map(val,arm[a]))-mean(map(val,arm[b]));vals[f]=v
        lo[f]=v-mean(map(missing,arm[b]));hi[f]=v+mean(map(missing,arm[a]))
        secondary[f]=int(all(map(val,arm[a])))-int(all(map(val,arm[b])))
    out=agg(vals)
    if out is None or len(observed)!=len(strata)*2:
        return dict(output,status="incomplete_strata",missing_planned_pairs=miss)
    inf=[v["difference"] for f in vals if (v:=agg(vals,f)) is not None]
    guard={}
    for g in G:
        # Conditional error rate among eligible opportunities only; language
        # guards consume only the matching language, never the other translation.
        eligible=[f for f in fam if g in fam[f]["eligible"]]
        ls=[g[:2]] if g in ("ru_error","uk_error") and plan["unit"]=="family" else langs
        per={};unknown=0
        for f in eligible:
            ds=[]
            for l in ls:
                for s in seeds:
                    pair=[score.get((f,m,l,s)) for m in (a,b)]
                    v=[None if r is None else r["guard_errors"][g] for r in pair]
                    if None in v:unknown+=1
                    else:ds.append(int(v[0])-int(v[1]))
            if ds:per[f]=mean(ds)
        # Guard populations may live in just one domain. Equal weight across
        # prespecified eligible families, not a post-hoc complete-case estimate.
        if unknown or not per:guard[g]={"status":"insufficient","unknown_pairs":unknown};continue
        roots=defaultdict(int)
        for f in per:roots[fam[f]["root"]]+=1
        ci=interval(mean(per.values()),bound([n/len(per) for n in roots.values()]))
        guard[g]={"excess":mean(per.values()),"ci":ci,"noninferior_if_random_sampling":ci[1]<.02,"eligible_units":len(per)}
    return dict(output,status="open_descriptive",primary=out,all_repeats=agg(secondary),missing_planned_pairs=miss,
                missing_best_worst=[agg(lo)["difference"],agg(hi)["difference"]],
                leave_one_unit_out_range=[min(inf),max(inf)] if inf else None,guards=guard)

def main():
    p=argparse.ArgumentParser();p.add_argument("plan");p.add_argument("scores");p.add_argument("plan_sha256");p.add_argument("scores_sha256");p.add_argument("a");p.add_argument("b");args=p.parse_args()
    try:
        pr,sr=[Path(f).read_bytes() for f in (args.plan,args.scores)]
        require(digest(pr)==args.plan_sha256 and digest(sr)==args.scores_sha256,"checksum mismatch")
        require([args.a,args.b] in P["comparison_pairs"],"not a registered contrast")
        if sr:require(sr.endswith(b"\n"),"incomplete JSONL")
        print(json.dumps(analyze(decode(pr),[decode(t) for t in sr.splitlines()],args.a,args.b),sort_keys=True,allow_nan=False))
    except (OSError,ValueError,KeyError,TypeError) as e:
        print("REJECT:",e,file=sys.stderr);return 2
    return 0
if __name__=="__main__":sys.exit(main())
