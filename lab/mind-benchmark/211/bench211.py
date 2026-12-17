"""AI World v2.0.0; offline evidence validation. Never generates or executes responses."""
import argparse
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
LIMIT = 8 * 1024 * 1024
NAMES = ("public", "dev-key", "plan", "attempts", "scores", "worlds", "coverage")
KEY = ("run_id","case_id","method_id","repeat")
TYPES = {"string":(str,), "integer":(int,), "number":(int,float), "array":(list,), "boolean":(bool,), "object":(dict,), "null":(type(None),)}

class Refusal(ValueError):
    pass

def need(ok, message):
    if not ok:
        raise Refusal(message)

def pairs(items):
    result = dict(items)
    need(len(result) == len(items), "duplicate JSON key")
    return result

def finite(x):
    value = float(x)
    need(math.isfinite(value), "non-finite number")
    return value

def decode(data):
    return json.loads(data, object_pairs_hook=pairs, parse_constant=finite, parse_float=finite)

def read(path):
    need(not path.is_symlink() and path.is_file(), f"not regular: {path.name}")
    with path.open("rb") as stream:
        buf = stream.read(LIMIT+1)
    need(len(buf)<=LIMIT, "byte limit")
    return buf

def digest(buf):
    return hashlib.sha256(buf).hexdigest()

def check(s, v, path="$"):
    # Only the documented closed subset used by our trusted bundled 2020-12 schemas.
    if "anyOf" in s:
        for option in s["anyOf"]:
            try: check(option,v,path); return
            except Refusal: pass
        raise Refusal(f"{path}: no matching variant")
    if "const" in s:
        need(v==s["const"], f"{path}: constant")
    if "enum" in s:
        need(v in s["enum"], f"{path}: enum")
    if "type" not in s:
        return
    need(type(v) in TYPES[s["type"]], f"{path}: type")
    if type(v) is str:
        need(len(v)>=s.get("minLength",0) and len(v)<=s.get("maxLength",LIMIT), f"{path}: length")
        need(not any(0xd800<=ord(c)<=0xdfff for c in v), f"{path}: invalid Unicode")
        if "pattern" in s:
            pat=s["pattern"].replace("$",r"\Z") if s["pattern"].endswith("$") else s["pattern"]
            need(re.search(pat,v) is not None,f"{path}: pattern")
        if s.get("format")=="date-time":
            need(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)",v),f"{path}: timezone")
            dt.datetime.fromisoformat(v.replace("Z","+00:00"))
    if type(v) in (float,int):
        need(v>=s.get("minimum",0),f"{path}: negative")
    if type(v) is dict:
        need(set(s["required"]) <= v.keys() <= s["properties"].keys(),f"{path}: fields")
        for k,x in v.items(): check(s["properties"][k],x,f"{path}.{k}")
    if type(v) is list:
        need(s.get("minItems",0)<=len(v)<=s.get("maxItems",20000),f"{path}: list size")
        for i,x in enumerate(v): check(s["items"],x,f"{path}[{i}]")

def schema(kind):
    need(kind in (*NAMES,"manifest"),"unknown schema")
    return decode(read(HERE/"schemas"/(kind+".json")).decode("utf8"))

def rows(kind, buf):
    need(len(buf)<=LIMIT, "byte limit")
    need(not buf or buf.endswith(b"\n"), "unterminated JSONL row")
    need(buf.count(b"\n")<=20000,"row limit")
    sch=schema(kind)
    result=[]
    for i,line in enumerate(buf.split(b"\n")[:-1],1):
        try:
            row=decode(line.decode("utf8"))
            check(sch,row)
        except (ValueError,UnicodeError,RecursionError) as e:
            raise Refusal(f"{kind}:{i}: {e}") from e
        result.append(row)
    return result

def index(rs, fields):
    result={}
    for r in rs:
        k=tuple(r[f] for f in fields)
        need(k not in result, "duplicate " + "/".join(fields))
        result[k]=r
    return result

def exposures(observations):
    return [{"observation":x["observation"], "allowed_tools":x["allowed_tools"]} for x in observations]

def corpus(observations, oracles, require_all=False):
    pub=index(observations,["case_id"])
    keys=index(oracles,["case_id"])
    if require_all: need(pub.keys()==keys.keys() and pub,"missing or extra dev keys")
    for k,r in keys.items():
        need(k in pub and pub[k]["family_id"]==r["family_id"],"orphan key or wrong family")
    return pub

def join(d):
    pub=corpus(d["public"],d["dev-key"])
    worlds=index(d["worlds"],["world_id"])
    for r in worlds.values():
        need(r["parent_id"] is None or (r["parent_id"],) in worlds,"unknown parent")
    # Linear ancestry walk; visited paths cannot be traversed repeatedly.
    done=set()
    for (wid,) in worlds:
        path=set()
        while wid is not None and wid not in done:
            need(wid not in path,"world cycle")
            path.add(wid);wid=worlds[(wid,)]["parent_id"]
        done.update(path)
    plan=index(d["plan"],KEY)
    need(plan and len({k[0] for k in plan})==1,"empty or mixed-run plan")
    for k,p in plan.items():
        need((k[1],) in pub and (p["world_id"],) in worlds and
             pub[(k[1],)]["world_ref"]==p["world_id"],"unknown or inconsistent observation/world")
    attempts=index(d["attempts"],["attempt_id"])
    primary={};fallback=[]
    events={k[0]:set(w["event_refs"]) for k,w in worlds.items()}
    for a in attempts.values():
        k=tuple(a[f] for f in KEY)
        need(k in plan,"unplanned attempt")
        p=plan[k]
        need(p["seed"]==a["seed"],"wrong seed")
        need(set(a["event_refs"])<=events[p["world_id"]],"event absent from assigned world")
        if a["fallback_for"] is None:
            need(k not in primary, "multiple original attempts")
            need((a["model_revision"],a["actor"],a["adapter_sha256"],a["environment"]) ==
                 (p["revision"],p["actor"],p["adapter_sha256"],p["environment"]),"primary provenance")
            primary[k]=a
        else:
            fallback.append((k,a))
        if a["status"] in ("ok","abstained"):
            need(a["raw_output"] is not None and a["output"] is not None,"empty success")
            need(decode(a["raw_output"])==a["output"],"original/output mismatch")
            # Python True==1, so validate decoded original independently.
            check(schema_answer(),decode(a["raw_output"]))
            need(a["output"]["abstain"]==(a["status"]=="abstained"),"abstention mismatch")
        else:
            need(a["output"] is None,"failed attempt with accepted output")
    for k,a in fallback:
        need(k in primary and primary[k]["attempt_id"]==a["fallback_for"],"fallback not linked to same original")
    index_keys=index(d["dev-key"],["case_id"])
    scores=index(d["scores"],KEY)
    for k,s in scores.items():
        need(k in plan and not(s["pass"] and not s["valid"]), "score inconsistent")
        if s["valid"] or s["pass"]:
            need((k[1],) in index_keys, "score without development key")
            need(k in primary and primary[k]["status"] in ("ok","abstained") and
                 s["evidence_ref"]==primary[k]["attempt_id"],"score not from original")
    cov=index(d["coverage"],["check_id"])
    for c in cov.values():
        if c["state"]=="pass": need(c["command"] and c["evidence_ref"],"pass without evidence")
        if None in c.values() and c["state"]!="pass": need(c["limitation"],"missing limitation")
    return {"schema_version":"2.0.0","planned":len(plan),"originals":len(primary),
            "missing":len(plan)-len(primary),"primary_ok":sum(x["status"]=="ok" for x in primary.values()),
            "abstained":sum(x["status"]=="abstained" for x in primary.values()),
            "fallback_rows":len(fallback),"scored":len(scores),"unscored":len(plan)-len(scores),
            "reported_passing_originals":sum(x["pass"] for x in scores.values()),
            "quality_verdict":None,"launch_authorization":False}

from functools import lru_cache
schema=lru_cache(maxsize=8)(schema)
def schema_answer():
    return schema("attempts")["properties"]["output"]["anyOf"][1]

def bundle(folder, manifest_sha, plan_sha):
    m=read(folder/"manifest.json")
    need(digest(m)==manifest_sha,"untrusted manifest")
    man=decode(m.decode("utf8"));check(schema("manifest"),man)
    files=index(man["files"],["path"])
    need(set(files)=={(k+".jsonl",) for k in NAMES},"missing or extra data file")
    d={}
    for k in NAMES:
        name=k+".jsonl";meta=files[(name,)]
        b=read(folder/name)
        need(meta["bytes"]==len(b) and meta["sha256"]==digest(b), "artifact digest/size mismatch")
        if k=="plan": need(digest(b)==plan_sha,"independent plan digest mismatch")
        d[k]=rows(k,b)
    return join(d)

def main():
    cli=argparse.ArgumentParser()
    sub=cli.add_subparsers(dest="mode",required=True)
    b=sub.add_parser("bundle");b.add_argument("dir",type=Path);b.add_argument("--manifest-sha",required=True);b.add_argument("--plan-sha",required=True)
    s=sub.add_parser("rows");s.add_argument("kind",choices=NAMES);s.add_argument("file",type=Path)
    co=sub.add_parser("corpus"); co.add_argument("public",type=Path);co.add_argument("dev_key",type=Path)
    p=sub.add_parser("model-input");p.add_argument("public",type=Path)
    a=cli.parse_args()
    try:
        if a.mode=="bundle": print(json.dumps(bundle(a.dir,a.manifest_sha,a.plan_sha),sort_keys=True))
        elif a.mode=="rows":
            rs=rows(a.kind,read(a.file));print(json.dumps({"shape_valid":len(rs),"cross_file_checks":False}))
        elif a.mode=="corpus":
            rs=corpus(rows("public",read(a.public)),rows("dev-key",read(a.dev_key)),True)
            print(json.dumps({"cases":len(rs),"families":len({x["family_id"] for x in rs.values()}),"scope":"open schema/pairing only"}))
        else:
            for x in exposures(rows("public",read(a.public))): print(json.dumps(x,ensure_ascii=False))
    except (ValueError,OSError,TypeError,RecursionError) as e: cli.exit(2,f"refused: {e}\n")

if __name__=="__main__": main()
