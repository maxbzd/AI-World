"""Deterministic synthetic-only controls and operating characteristics (Python >=3.12)."""
import hashlib, json, math, random, sys
from pathlib import Path
from statistics import NormalDist
from analyze import P,G,Z,K,ALPHA,analyze,bound

def fixture(world=False):
    ds=["world"] if world else P["strata"]
    langs=["aggregate"] if world else ["ru","uk"]
    plan=dict(unit="world" if world else "family",strata=ds,languages=langs,seeds=[23001],families=[],methods={m:dict(revision=P["methods"][m],started=True) for m in ("q4","rules")},budget_id="zero-offline",run_id="synthetic-230")
    rows=[]
    for d in ds:
        for j in range(8 if world else 6):
            f=d+"-"+str(j);plan["families"].append(dict(id=f,stratum=d,root=f,eligible=G[:]))
            for m in plan["methods"]:
                for l in langs:
                    # Both language renderings deliberately agree: ICC=1, not n=96.
                    passed=j < (3 if m=="q4" else 2)
                    rows.append(dict(run_id=plan["run_id"],budget_id=plan["budget_id"],revision=P["methods"][m],method=m,family=f,language=l,seed=23001,status="scored",a_valid=True,b_valid=True,relation_ok=passed,guard_errors={g:False for g in G},incidents={z:0 for z in Z},exposure={z:1 for z in Z}))
    return plan,rows
def wilson(x,n):
    z=NormalDist().inv_cdf(.975);p=x/n
    h=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n));den=1+z*z/n
    return [max(0,(p+z*z/(2*n)-h)/den),min(1,(p+z*z/(2*n)+h)/den)]
def mc(n,mu,q,rng,trials=5000):
    # Pr(+1)=(q+mu)/2; Pr(-1)=(q-mu)/2. Two renderings and repetitions of
    # each independent family are perfectly correlated, fed once per family.
    if not abs(mu)<=q<=1:raise ValueError("discordance")
    pos=(q+mu)/2;neg=(q-mu)/2
    h=math.sqrt(2*math.log(2*K/ALPHA)/n)
    wins=covered=0
    for _ in range(trials):
        a=rng.binomialvariate(n,pos)
        b=rng.binomialvariate(n-a,neg/(1-pos)) if pos<1 else 0
        delta=(a-b)/n
        wins+=delta-h>.05;covered+=abs(delta-mu)<=h
    return dict(N=n,true_difference=mu,discordance=q,trials=trials,practical_wins=wins,win_rate=wins/trials,win_rate_wilson95=wilson(wins,trials),coverage=covered/trials,coverage_wilson95=wilson(covered,trials),interpretation="false wins" if mu<=.05 else "power")
def plan_power():
    z=NormalDist();c=math.sqrt(2*math.log(2*K/ALPHA))+math.sqrt(2*math.log(1/.10))
    n=8*math.ceil((c/.05)**2/8)
    return dict(robust_sufficient_independent_families=n,model_calls_per_arm_at_n=n*2*2*3,robust_90pct_detectable_true_gap_at_48=.05+c/math.sqrt(48),sd_sensitivity=[dict(cluster_difference_sd=s,normal_heuristic_balanced_n=8*math.ceil(((z.inv_cdf(1-ALPHA/(2*K))+z.inv_cdf(.90))*s/.05)**2/8),normal_heuristic_detectable_at_48=.05+(z.inv_cdf(1-ALPHA/(2*K))+z.inv_cdf(.90))*s/math.sqrt(48)) for s in (.15,.30,.50,1)],note="Normal approximation is a planning sensitivity, not the sample required by our conservative decision rule. No real blinded pilot variance measured.")
def evidence():
    power=plan_power();rng=random.Random(23042)
    sims=[mc(n,m,q,rng) for n in (48,512,power["robust_sufficient_independent_families"]) for q in (.2,.8) for m in (0.,.05,.10,.20)]
    p,r=fixture();w,wr=fixture(True)
    return dict(scope="fixture/lab ONLY; not a model trial",power=power,alpha=ALPHA,K=K,per_contrast_nominal_two_sided=ALPHA/K,analytic_familywise_noncoverage_upper=ALPHA,monte_carlo=sims,example=analyze(p,r,"q4","rules"),world_example=analyze(w,wr,"q4","rules"),details="Wilson intervals describe Monte Carlo sampling uncertainty, not the effect CI. A union bound covers arbitrary dependence across the 36 tests; simulations are marginal, no assumption of independent methods.")
def save(dest):
    d=Path(dest);d.mkdir(parents=True,exist_ok=True);p,r=fixture()
    for name,contents in [("plan.json",json.dumps(p,sort_keys=True)+"\n"),("scores.jsonl","".join(json.dumps(x,sort_keys=True)+"\n" for x in r))]:
        raw=contents.encode();(d/name).write_bytes(raw);print(name,hashlib.sha256(raw).hexdigest())
if __name__=="__main__":
    if len(sys.argv)>1:save(sys.argv[1])
    else:print(json.dumps(evidence(),indent=2,sort_keys=True,allow_nan=False))
