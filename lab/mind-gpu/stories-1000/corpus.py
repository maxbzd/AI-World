"""Curate public authored stories; no network or model calls. Python 3.10+."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import re
import unicodedata

ROOT = Path(__file__).resolve().parent
SCHEMA = "gpu-resident-sft/v1"
DOMAINS = {"shift", "art", "enterprise", "research", "ties", "commons", "pathway"}
GRAPH = [
    set("timing record material count rule testimony silence possession removal".split()),
    set("capacity identity externality queue reversibility demand attribution geometry liquidity scope preference allocation selection commoncause feedback representation coordination availability timing dependency persistence".split()),
    set("sequence reconcile stage measure trace triangulate isolate reserve adapt price confirm standardize preserve correct".split())
]
FIELDS = {"id", "origin", "language", "domain", "scene", "intent", "mechanism", "graph", "branches", "missing"}
ID = re.compile(r"[a-z][a-z0-9-]{1,79}\Z")
TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
def require(x, msg):
    if not x:
        raise ValueError(msg)

def unique(pairs):
    d = {}
    for k,v in pairs:
        require(k not in d, "duplicate JSON field: "+k)
        d[k] = v
    return d

def read_stories(path=ROOT/"stories.jsonl"):
    return [json.loads(line, object_pairs_hook=unique) for line in path.read_text(encoding="utf-8").splitlines()]

def canonical(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)

def digest(b):
    return sha256(b).hexdigest()

def tokens(s):
    return tuple(re.sub(r"\d+", "#", w) for w in
                 TOKEN.findall(unicodedata.normalize("NFKC",s).casefold().replace("ё","е")))

def shingles(s):
    w = tokens(s)
    return set((t,) for t in w if len(t)>3) | set(zip(w,w[1:])) | set(zip(w,w[1:],w[2:]))

def sim(a,b):
    return len(a & b)/len(a | b) if a or b else 1.0

def prose(s, length=12):
    return type(s) is str and length <= len(s.strip()) <= 2000 and not any(
        unicodedata.category(c) in {"Cc","Cf"} for c in s)

def feature(r):
    return [shingles(r["scene"]),
            set.union(*(shingles(b["cue"]+" "+b["action"]+" "+b["reason"]) for b in r["branches"])),
            shingles(r["intent"])]

def audit(rows, reviews):
    require(bool(rows), "empty inventory")
    seen = {k:set() for k in ("id","origin","mechanism","scene")}
    graphs, feats, by = {}, {}, {}
    for r in rows:
        require(type(r) is dict and set(r)==FIELDS, "unexpected story fields")
        i=r["id"]
        require(type(i) is str and ID.fullmatch(i), "invalid id")
        require(type(r["origin"]) is str and ID.fullmatch(r["origin"]), "invalid origin")
        require(r["language"]=="ru", "translations belong to an existing origin, not this source inventory")
        require(type(r["domain"]) is str and r["domain"] in DOMAINS, "unknown domain")
        require(type(r["graph"]) is list and len(r["graph"])==3 and
                all(type(v) is str and v in a for v,a in zip(r["graph"],GRAPH)), "unknown graph primitive")
        require(type(r["mechanism"]) is str and re.fullmatch(r"[a-z]+>[a-z]+>[a-z]+",r["mechanism"]), "invalid mechanism")
        require(prose(r["scene"],70) and prose(r["intent"]), "missing scene or intent")
        for k in seen:
            v = tokens(r[k]) if k=="scene" else r[k]
            require(v not in seen[k], "duplicate "+k+": "+i)
            seen[k].add(v)
        b=r["branches"]; m=r["missing"]
        require(type(b) is list and len(b)==2 and all(type(v) is dict and set(v)=={"cue","action","reason"} for v in b), "need two explicit evidenced branches")
        require(all(prose(s) for v in b for s in v.values()),"bad evidence / action / explanation")
        for key in ("cue","action","reason"):
            require(tokens(b[0][key])!=tokens(b[1][key]),"no qualitative contrast in "+key)
        require(type(m) is dict and m.get("kind") in {"ask","check","defer"}
                and prose(m.get("action")) and prose(m.get("reason")), "bad evidence-withheld target")
        base={"kind","action","reason"}
        if m["kind"]=="defer":
            require(set(m)==base|{"defer_plan"}, "defer needs an explicit plan")
            plan=m["defer_plan"]
            require(type(plan) is dict and set(plan)=={"hold","interim","resume"} and
                    all(prose(v) and v.casefold() in m["action"].casefold() for v in plan.values()) and
                    len(set(plan.values()))==3, "defer needs distinct interim, hold and resumption")
        else:
            require(set(m)==base,"ask/check may not carry a defer plan")
        require(all(tokens(m["action"])!=tokens(bb["action"]) for bb in b), "masked answer parrots full-information action")
        require(all(bb["cue"].casefold() not in r["scene"].casefold() for bb in b), "decisive cue exposed in masked scene")
        by[i]=r; graphs[i]=tuple(r["graph"]); feats[i]=feature(r)
    pending=set(); nearest=[]; pairs=0
    for a,b in combinations(sorted(by),2):
        pairs+=1
        scene,decision,intent=[sim(x,y) for x,y in zip(feats[a],feats[b])]
        if max(scene,decision)>=.60 or (scene>=.34 and decision>=.34):
            raise ValueError("possible copied setting/decisions, revise or remove: "+a+"/"+b)
        nearest.append((round(.5*scene+.4*decision+.1*intent,6),a,b))
        if graphs[a]==graphs[b]:
            pending.add(a+"/"+b)
    require(type(reviews) is dict and set(reviews)==pending, "unreviewed or stale coarse-graph collisions: "+str(sorted(set(reviews)^pending)))
    for k,v in reviews.items():
        require(type(v) is dict and set(v)=={"distinction","source_sha256"} and prose(v["distinction"],60)
                and v["source_sha256"]==digest(canonical([by[i] for i in k.split("/")]).encode()),"review no longer matches story text: "+k)
    return {"authored_stories":len(rows),"screened_pairs":pairs,"coarse_graphs":len(set(graphs.values())),
            "author_reviewed_collisions":sorted(pending),"nearest_lexical_screen":sorted(nearest,reverse=True)[:10],
            "domain_counts":dict(Counter(r["domain"] for r in rows)),
            "masked_policy_counts":dict(Counter(r["missing"]["kind"] for r in rows))}

# Independent reviewer found these different narratives share a functional contrast.
# Placement is by the indivisible component, not by the name, city, or lexical match.
FUNCTIONAL = {"bookcart":"audience-flow-vs-offer", "marketday":"audience-flow-vs-offer"}
# Whole-family holdout adds a true defer case, rather than relabeling an ask/check.
DEFER_DEV = frozenset({"oral"})

def read_renderings(path=ROOT/"renderings.json"):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)

def render(spec, view, alternate=False):
    p = spec["parts"].copy()
    text = spec["neutral_alt"] if alternate else spec["variants"][view]
    p.insert(spec["positions"][view],text)
    return " ".join(p)

def project(r, spec=None, alternate=False):
    if spec is None:
        spec = read_renderings()[r["id"]]
    family=FUNCTIONAL.get(r["id"], r["id"])
    split="validation" if r["domain"]=="commons" or family in FUNCTIONAL.values() or family in DEFER_DEV else "train"
    base="s1000-"+r["id"]
    for idx, (view, b) in enumerate(zip(("a","b","masked"),[*r["branches"],r["missing"]])):
        # No mask marker, oracle title, hypothesis, permission, branch label, or consequence in user text.
        obs=render(spec,idx,alternate=alternate and idx==2)
        group=base+"-"+view
        yield {"schema_version":SCHEMA,"language":"ru","split":split,"family_id":"s1000-"+family,
               "case_id":group+"-ru","scene_or_world_id":"world-"+base,"observation":obs,
               "target":{"intent":r["intent"],"first_step":b["action"],"rationale":b["reason"],"abstain":b.get("kind")=="defer"},
               "provenance":{"source_id":r["origin"],"causal_template":r["mechanism"],
                             "translation_group":group,"kind":"authored_synthetic"}}

def audit_renderings(rows,renderings):
    require(type(renderings) is dict and set(renderings)=={r["id"] for r in rows}, "missing/stale rendition")
    coverage=[set(),set(),set()]
    alt_count=0
    for r in rows:
        spec=renderings[r["id"]]
        require(type(spec) is dict and set(spec) in ({"parts","positions","variants"},
                {"parts","positions","variants","neutral_alt"}), "rendition fields")
        parts,pos,variants=[spec[k] for k in ("parts","positions","variants")]
        require(type(parts) is list and len(parts)>=2 and all(prose(x) for x in parts), "bad narrative context")
        require(type(variants) is list and len(variants)==3 and all(prose(x) for x in variants)
                and len({tokens(x) for x in variants})==3, "need three different contextual sentences")
        require(type(pos) is list and len(pos)==3 and all(type(x) is int and 0<=x<=len(parts) for x in pos),"bad rendition position")
        if "neutral_alt" in spec:
            require(prose(spec["neutral_alt"]) and all(tokens(spec["neutral_alt"])!=tokens(v) for v in variants),
                    "invalid irrelevant-edit control")
            alt_count+=1
        for i,j in enumerate(pos):
            coverage[i].add("start" if j==0 else "end" if j==len(parts) else "middle")
        masked_variants=[render(spec,2)]
        if "neutral_alt" in spec:
            masked_variants.append(render(spec,2,True))
        require(all(v.casefold() not in m.casefold() for v in variants[:2] for m in masked_variants),
                "full-information sentence exposed in uncertainty rendition")
    require(all(p=={"start","middle","end"} for p in coverage), "fixed sentence placement is not allowed")
    return alt_count

def build(rows,reviews,renderings=None):
    if renderings is None:
        renderings=read_renderings()
    summary=audit(rows,reviews)
    summary["irrelevant_edit_controls"]=audit_renderings(rows,renderings)
    summary["renderer_sha256"]=digest(canonical(renderings).encode())
    payload={}; metadata={}
    allrows=[row for r in sorted(rows,key=lambda r:r["id"]) for row in project(r,renderings[r["id"]])]
    for k in ("train","validation"):
        batch=[r for r in allrows if r["split"]==k]
        require(bool(batch), "missing public split "+k)
        name=k+".jsonl"
        payload[name]="".join(canonical(r)+"\n" for r in batch).encode()
        metadata[name]={"sha256":digest(payload[name]),"rows":len(batch),"stories":len({r["provenance"]["source_id"] for r in batch}),"families":len({r["family_id"] for r in batch}),"defer_rows":sum(r["target"]["abstain"] for r in batch)}
    manifest={"schema_version":SCHEMA,"closed_test_included":False,"train_is_open":True,"validation_is_open":True,
              "files":metadata,"audit":summary,"status":"public_development_only",
              "meaning_of_counts":"one source vignette; three views, not three stories", "language":"ru",
              "independent_review":"external and SHA-specific; not self-certified",
              "private_exam_overlap":"not assessed by producer","engine_replays":0}
    payload["manifest.json"]=(canonical(manifest)+"\n").encode()
    return payload

def public():
    return build(read_stories(),json.loads((ROOT/"collision_review.json").read_text(encoding="utf-8"),object_pairs_hook=unique))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["audit","export"])
    parser.add_argument("destination",type=Path,nargs="?")
    args=parser.parse_args()
    data=public()
    if args.command=="audit":
        if args.destination: parser.error("audit takes no destination")
        expected=(ROOT/"manifest.json").read_bytes()
        require(expected==data["manifest.json"],"committed manifest drift")
        print(expected.decode().strip())
        return
    if args.destination is None: parser.error("export requires a NEW directory")
    require((ROOT/"manifest.json").read_bytes()==data["manifest.json"],"manifest drift; do not train")
    # A failed or interrupted run never becomes a valid packet: manifest is created last.
    args.destination.mkdir(mode=0o700,parents=False,exist_ok=False)
    for name,content in data.items():
        with (args.destination/name).open("xb") as f:
            f.write(content)

if __name__=="__main__":
    main()
