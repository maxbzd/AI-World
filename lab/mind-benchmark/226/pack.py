"""Build the #226 training-only packet; no network, model, account or hidden tests."""
from pathlib import Path
from collections import Counter, defaultdict
from itertools import combinations
import copy, csv, hashlib, json, re, sys
from datetime import datetime
HERE=Path(__file__).resolve().parent
BASE="ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3"
F203="522d9169de703aadf66ebd86b2e2e42409e6036b"
F211="213b0c311d43d9e4e118c4194d90b493cf4de68e"
PINS={"train.jsonl":"75651370f2a28c902a1083cae6ac463e521e8b4fbe58516f4a91a113f0aa24e8","train_targets.jsonl":"a98903674ac00b8ddd65dabaf9cb1efc10a6762b0f4287e3d50cc3df0de532be"}
SPLITS=("train","validation")
FILES=("train.jsonl","validation.jsonl","preferences.jsonl","uncertain.jsonl","forecasts.jsonl","outcomes.jsonl")
def ck(ok,msg):
    if not ok: raise ValueError(msg)
def sha(b): return hashlib.sha256(b).hexdigest()
def enc(x): return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
def blob(x):return (enc(x)+"\n").encode()
def rows(xs):return b"".join(blob(x) for x in xs)
def unique(pairs):
    d={}
    for k,v in pairs:
        ck(k not in d,"duplicate JSON key");d[k]=v
    return d
def load(s):
    def bad(v):raise ValueError("non-finite JSON")
    return json.loads(s,object_pairs_hook=unique,parse_constant=bad)
def readrows(p):return [load(x) for x in p.read_text().splitlines()]
def psv(name):
    return list(csv.reader([l for l in (HERE/name).read_text().splitlines() if l and not l.startswith("#")],delimiter="|",quoting=csv.QUOTE_NONE))
def obsid(*ss):
    return sha(("226|"+"|".join(map(str,ss))).encode())[:20]
def tokens(s):return set(re.findall(r"[^\W\d_]{3,}",s.casefold().replace("ё","е")))
def jac(a,b):return len(a&b)/max(1,len(a|b))
def prepare():
    branches={k:r for k,*r in psv("branches.psv")}
    catalog={}
    for row in psv("stories.psv"):
        slug,split,atlas,mech,g,h,ru,uk,ar,au,br,bu,m,n,p,rr,ur=row
        ck(slug not in catalog,"duplicate family source")
        pred0,pred1,end0,end1=branches[slug]
        catalog[slug]=dict(split=split,atlas=atlas,mechanism=mech,goals=[g,h],obs=[ru,uk],actions=[[ar,br],[au,bu]],cash=[int(m),int(n)],rank=p,reason=[rr,ur],origin="authored",forecast=[pred0,pred1],after=[end0,end1])
    ck(set(branches)==set(catalog),"authored continuations")
    for row in psv("core-stories.psv"):
        slug,split,atlas,mech,g,h,ru,uk,ar,au,br,bu,rr,ur=row
        ck(slug not in catalog,"duplicate family source")
        catalog[slug]=dict(split=split,atlas=atlas,mechanism=mech,goals=[g,h],obs=[ru,uk],actions=[[ar,br],[au,bu]],rank="A",reason=[rr,ur],origin="core")
    return catalog
def corechecks(e,p):
    # Count alone cannot identify a changed step or an incorrectly overwritten plan.
    k=e["key"].split("-")[0];before=e["before"]; old=before["plans"]
    ck(len(e["arms"])==2,"both core arms")
    for i,(a,w) in enumerate(zip(e["arms"],p[k])):
        d=a["after"];plans=d["plans"]
        ck(type(a["ok"]) is bool and a["ok"]==w["ok"] and len(plans)==w["plans"],"core forecast mismatch")
        ck(d["cash_minor"]==before["cash_minor"] and d["events"]==before["events"]+1,"cash/event invariant")
        ck(a["minutes"]==(5 if a["ok"] else 0),"unexpected minutes")
        if not a["ok"]:ck(plans==old,"rejected action changed agenda")
        if k=="carton" and i==0:ck(plans[-1]["next"]=="Уточнить окно приёма","carton step")
        if k=="labels" and i==0:ck(plans[0]["steps"]==old[0]["steps"]+1 and plans[0]["next"]=="Сверить две спорные этикетки","missing label update")
        if k=="rehearsal" and i==1:ck(plans[0]["id"]==old[0]["id"] and plans[0]["next"]=="Повторно попросить","wrong reopened plan")
        if k=="drawer" and i==0:ck(plans[0]==old[0] and plans[1]["goal"]=="Схема расположения инструмента","independent plan lost")
        if k=="drawer" and i==1:ck(plans[0]["id"]==old[0]["id"] and plans[0]["next"]=="Составить схему секций","drawer alternate")
def build():
    cat=prepare(); core=readrows(HERE/"core.jsonl");forecasts=load((HERE/"predictions.json").read_text());actions=load((HERE/"actions.json").read_text())
    corekeys={s for s,c in cat.items() if c["origin"]=="core"}
    expected={s+x for s in corekeys for x in ("","-rep")}
    ck(set(forecasts)==corekeys and {x["key"] for x in core}==expected and len(core)==len(expected),"missing played replay")
    ck({(x["key"],x["seed"]) for x in actions}=={(x["key"],x["seed"]) for x in core},"played input mismatch")
    by=defaultdict(list)
    for e in core:corechecks(e,forecasts);by[e["key"].split("-")[0]].append(e)
    out={s:[] for s in FILES}
    for slug,c in cat.items():
        fid=obsid("family",slug); split=c["split"]; typ=c["origin"]
        wid=obsid("root",slug);label=c["rank"]
        check=label in ("A","B");j=int(label=="B")
        ck(split in SPLITS and label in "AB?=" and len(label)==1,"author label")
        for l,lang in enumerate(("ru","uk")):
            case=obsid("case",slug,lang);goal=c["goals"][l]; aa=c["actions"][l]
            base=dict(case_id=case,family_id=fid,world_group=wid,language=lang,source=typ,split=split)
            # Identifiers, candidate list and intervention metadata are not resident observations.
            reason=c["reason"][l]; o=c["obs"][l]
            if check:
                output=dict(intent=goal,first_step=aa[j],rationale=reason,abstain=False)
                out[split+".jsonl"].append({**base,"observation":o,"target":output})
                if split=="train":
                    out["preferences.jsonl"].append({**base,"observation":o,"chosen":aa[j],"rejected":aa[1-j],"reason":reason,
                          "confidence":"explicit_or_strongly_supported","annotator":"synthetic_rule_from_authored_intent","evidence_scope":"first_step_fit_not_human_choice"})
            else:
                out["uncertain.jsonl"].append({**base,"observation":o,"alternatives":aa,"decision":"tie" if label=="=" else "unclear",
                      "reason":reason,"confidence":"not_rankable","eligible_sft":False,"eligible_preference":False})
        if typ=="authored":
            replicas=[(0,{"parent_ref":wid,"arms":[dict(event=z,cash_minor=m) for z,m in zip(c["after"],c["cash"])]})]
        else:replicas=[(e["seed"],{"parent_ref":e["before"]["digest"],"arms":e["arms"]}) for e in by[slug]]
        for seed,e in replicas:
            for i,a in enumerate(e["arms"]):
                ident=dict(family_id=fid,world_group=wid,seed=seed,base_ref=e["parent_ref"],arm=("A","B")[i],split=split)
                # Budget is the available envelope, not equal realised costs.
                out["forecasts.jsonl"].append({**ident,"at":0,"budget_id":obsid("equal-envelope",slug,seed),"prediction":c["forecast"][i] if typ=="authored" else forecasts[slug][i],"actor":"fixture","environment":"lab","source":typ})
                out["outcomes.jsonl"].append({**ident,"at":1,"observation":a,"actor":"fixture" if typ=="authored" else "rules","environment":"lab" if typ=="authored" else "core","currency":"UAH","source":typ})
    return {k:sorted(v,key=lambda x:enc([x.get("case_id",""),x.get("family_id",""),x.get("seed",0),x.get("arm","")])) for k,v in out.items()}
def verify(data):
    cat=prepare(); fam={obsid("family",k):v for k,v in cat.items()};groups={}; seen=set(); views=defaultdict(dict)
    for s in ("train.jsonl","validation.jsonl","uncertain.jsonl"):
        for row in data[s]:
            f=row["family_id"];c=fam[f];sp=row["split"];w=row["world_group"];l=("ru","uk").index(row["language"]);k=row["case_id"]
            ck(groups.setdefault(w,sp)==sp and c["split"]==sp,"related world split")
            slug=next(k0 for k0,c0 in cat.items() if c0 is c)
            ck(k==obsid("case",slug,row["language"]) and w==obsid("root",slug),"wrong case or world lineage")
            ck(k not in seen,"duplicate case");seen.add(k)
            ck(l not in views[f],"duplicate translated view");views[f][l]=row
            ck(row["observation"]==c["obs"][l],"future or altered observation")
            ck(set(row)==set("case_id family_id world_group language source split observation".split())|({"target"} if s!="uncertain.jsonl" else set("alternatives decision reason confidence eligible_sft eligible_preference".split())),"unexpected sample fields")
            if s!="uncertain.jsonl":
                ck(c["rank"] in ("A","B") and s==sp+".jsonl","invalid sft eligibility")
                t=row["target"];j=int(c["rank"]=="B");ck(t==dict(intent=c["goals"][l],first_step=c["actions"][l][j],rationale=c["reason"][l],abstain=False),"changed target")
            else:ck(c["rank"] in ("?","=") and row["eligible_sft"] is row["eligible_preference"] is False,"ambiguous target")
    ck(set(views)==set(fam) and all(set(ls)=={0,1} for ls in views.values()),"missing family or translation")
    prefs=data["preferences.jsonl"];train={x["case_id"]:x for x in data["train.jsonl"]}
    ck(len(prefs)==len(train) and {p["case_id"] for p in prefs}==set(train),"ranking exclusion")
    for p in prefs:
        t=train[p["case_id"]];l=("ru","uk").index(t["language"]); c=fam[t["family_id"]]
        ck(p["observation"]==t["observation"] and p["chosen"]==t["target"]["first_step"] and p["rejected"]==c["actions"][l][int(c["rank"]!="B")] and p["reason"]==t["target"]["rationale"],"preference inconsistent with intent")
        ck(p["annotator"]=="synthetic_rule_from_authored_intent","not a human label")
    def key(x):return (x["family_id"],x["seed"],x["arm"])
    expected={(obsid("family",s),seed,arm) for s,c in cat.items() for seed in ([0] if c["origin"]=="authored" else [v["seed"] for v in load((HERE/"actions.json").read_text()) if v["key"].split("-")[0]==s]) for arm in ("A","B")}
    pred={key(x):x for x in data["forecasts.jsonl"]};ends={key(x):x for x in data["outcomes.jsonl"]}
    ck(set(pred)==expected and set(ends)==expected,"missing planned paired arm")
    ck(len(pred)==len(data["forecasts.jsonl"]) and len(ends)==len(data["outcomes.jsonl"]) and set(pred)==set(ends),"lost endpoint")
    for (f,sd,i),p in pred.items():
        e=ends[(f,sd,i)];q=pred.get((f,sd,"B" if i=="A" else "A"),{})
        ck(p["base_ref"]==e["base_ref"]==q.get("base_ref") and p["budget_id"]==q["budget_id"],"mismatched pair start/budget")
        ck(p["at"]==0 and e["at"]==1 and set(p)==set("family_id world_group seed base_ref arm split at budget_id prediction actor environment source".split()),"time boundary")
        ck(e["source"]==fam[f]["origin"] and e["environment"]==("core" if fam[f]["origin"]=="core" else "lab"),"source laundering")
    ck(len(set(c["mechanism"] for c in cat.values()))==len(cat),"mechanism alias")
    for l in (0,1):
        for ca,cb in combinations(cat.values(),2):
            ck(jac(tokens(ca["obs"][l]),tokens(cb["obs"][l]))<.65,"near text duplicate")
    return views
def bias():
    ret=defaultdict(Counter)
    for c in prepare().values():
        if c["origin"]!="authored":continue
        s=c["split"];k=c["rank"]
        if k not in ("A","B"):ret[s]["unranked"]+=1;continue
        w=int(k=="B");m=c["cash"];ret[s]["supports_more_income" if m[w]>m[1-w] else "rejects_more_income" if m[w]<m[1-w] else "equal_cash"]+=1
    return dict(ret)
def main(argv):
    op=argv[0];data=build()
    if op=="red":
        data["train.jsonl"][0]["observation"]+=" AFTER THE DECISION";verify(data);return
    verify(data)
    if op=="build":
        dest=Path(argv[1]);dest.mkdir();[(dest/n).write_bytes(rows(v)) for n,v in data.items()]
    elif op=="check":
        for n,v in data.items():ck((HERE/n).read_bytes()==rows(v),"changed "+n)
        print(enc({"families":len(prepare()),"counts":{n:len(x) for n,x in data.items()},"authored_income_audit":bias()}))
    elif op=="public":
        for r in data["train.jsonl"]+data["validation.jsonl"]+data["uncertain.jsonl"]:
            print(enc(dict(case_id=r["case_id"],family_id=r["family_id"],variant="training-interface-only",language=r["language"],split="open",world_ref=r["world_group"],observation=r["observation"],allowed_tools=[])))
    elif op=="project":
        s=argv[1];ck(s in SPLITS,"not a learning partition")
        for r in data[s+".jsonl"]:print(enc({"input":r["observation"],"output":r["target"]}))
    else:raise ValueError("unknown command")
if __name__=="__main__":
    try:main(sys.argv[1:])
    except (ValueError,KeyError,TypeError,IndexError,OSError) as e:print(str(e),file=sys.stderr);sys.exit(2)
