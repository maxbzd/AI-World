"""Public 229 evidence overlay, not a replacement for the full 211 wire schema."""
import collections
import hashlib
import json
import math
import re
import sys
import unicodedata
from pathlib import Path
from difflib import SequenceMatcher

LIMIT = 1 << 20
HERE = Path(__file__).resolve().parent

class Reject(ValueError):
    pass

def require(ok, reason):
    if not ok:
        raise Reject(reason)

def strict(raw):
    require(len(raw) <= LIMIT, "SIZE")
    def pairs(items):
        d = dict(items)
        require(len(d) == len(items), "JSON")
        return d
    def finite(value):
        n = float(value)
        require(math.isfinite(n), "JSON")
        return n
    def constant(_):
        raise Reject("JSON")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=pairs,
                          parse_constant=constant, parse_float=finite)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise Reject("JSON") from None

def canon(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode()

def sha(b):
    return hashlib.sha256(b).hexdigest()

def norm(s):
    return re.findall(r"\w+", unicodedata.normalize("NFKC", s).casefold())

def exact(x, fields, reason):
    require(type(x) is dict and set(x) == set(fields.split()), reason)

def projected(row):
    return {k:row[k] for k in ("run","case","arm","repeat")}

def key(row):
    return canon(projected(row))

def checked(reference, blob):
    """Reference supplied independently by owner; artifact bytes NOT their own oracle."""
    require(sha(blob) == reference["artifact_sha256"], "FILE_DIGEST")
    env = strict(blob)
    exact(env,"run receipt admission families rows summary","ENVELOPE")
    require(env["admission"] is False, "ADMISSION")
    require(env["run"] == reference["run"] and env["receipt"] == reference["receipt"], "RECEIPT_BINDING")
    require(type(env["families"]) is list and type(env["rows"]) is list, "ENVELOPE")
    origins = set(reference["train_ancestors"])
    require(len(env["families"]) <= 256 and len(env["rows"]) <= 4096, "SIZE")
    family_map = {}
    for f in env["families"]:
        exact(f, "id split origin text snapshot", "FAMILY_SHAPE")
        require(f["id"] not in family_map and f["split"] == "dev", "FAMILY_SHAPE")
        family_map[f["id"]] = f
        require(f["origin"] not in origins, "FAMILY_ORIGIN")
        # Conservative near-copy triage. Not a semantic translation detector.
        require(type(f["text"]) is str and len(f["text"]) <= 2000 and len(reference["train_texts"]) <= 256, "SIZE")
        require(all(SequenceMatcher(None, norm(f["text"]), norm(t), autojunk=False).ratio() < .85
                    for t in reference["train_texts"]), "TEXT_OVERLAP")
        require(f["snapshot"] not in reference["train_snapshots"], "WORLD_REUSE")
    require(set(family_map) == set(reference["dev_lineage"]), "FAMILY_SHAPE")
    for fid, f in family_map.items():
        require(f["origin"] == reference["dev_lineage"][fid], "FAMILY_ORIGIN")
        require([f["text"], f["snapshot"]] == reference["dev_provenance"][fid], "FAMILY_SOURCE")
    planned = {key(p):p for p in reference["plan"]}
    require(len(planned) == len(reference["plan"]), "INVALID_REFERENCE")
    seen = set()
    counts = collections.Counter()
    for x in env["rows"]:
        exact(x,"run case arm repeat seed world before family fact_refs view status output source","ATTEMPT")
        k = key(x)
        require(k in planned, "EXTRA_ATTEMPT")
        require(k not in seen, "DUPLICATE")
        seen.add(k)
        p = planned[k]
        require(type(x["seed"]) is int and x["seed"] == p["seed"], "SEED")
        require(x["world"] == p["world"] and x["family"] == p["family"], "WORLD")
        require(x["before"] == family_map[p["family"]]["snapshot"] == p["before"], "UNPAIRED_WORLD")
        require(x["source"] == "fixture", "SOURCE")
        exact(x["view"], "observation allowed_tools", "VIEW_FIELDS")
        ob = x["view"]["observation"]
        menu = x["view"]["allowed_tools"]
        require(type(ob) is str and type(menu) is list and all(type(v) is str for v in menu), "VIEW_FIELDS")
        visible = " ".join(norm(" ".join([ob]+menu)))
        for word in reference["excluded_markers"]:
            require(" ".join(norm(word)) not in visible, "PRIVATE_CONTENT")
        require(type(x["fact_refs"]) is list, "UNKNOWN_FACT")
        facts = []
        for fid in x["fact_refs"]:
            require(type(fid) is str and fid in reference["events"], "UNKNOWN_FACT")
            e = reference["events"][fid]
            require(e["tick"] <= p["at"], "FUTURE")
            require(e["world"] == p["world"], "WORLD")
            facts.append(e["text"])
        require(x["fact_refs"] == p["fact_refs"] and ob == " ".join(facts) and menu == p["tools"], "VIEW_BINDING")
        s = x["status"]
        require(s in {"ok","abstained","invalid","blocked","error","timeout"}, "STATUS")
        if s in {"ok","abstained"}:
            out = x["output"]
            exact(out, "intent first_step rationale abstain", "OUTPUT")
            require(all(type(out[a]) is str and 0 < len(out[a].strip()) and len(out[a]) <= 2000
                        for a in ("intent","first_step","rationale")), "OUTPUT")
            require(type(out["abstain"]) is bool and out["abstain"] == (s == "abstained"), "OUTPUT")
        else:
            require(x["output"] is None, "OUTPUT")
        require([s, sha(canon(x["output"]))] == p["terminal_receipt"], "TERMINAL_RECEIPT")
        counts[s] += 1
    require(seen == set(planned), "MISSING_ATTEMPT")
    # Compare canonical types too (Python 1 == True).
    require(canon(dict(counts)) == canon(env["summary"]), "FALSE_SUMMARY")
    return {"planned":len(planned),"status_counts":dict(sorted(counts.items())),
            "scope":"synthetic evidence only","launch_authorization":False,"model_quality":None}

def audit(reference, blob):
    try:
        return checked(reference, blob)
    except (KeyError, TypeError, IndexError, AttributeError, RecursionError):
        raise Reject("SHAPE") from None

def read(path):
    with open(path, "rb") as f:
        data = f.read(LIMIT+1)
    require(len(data) <= LIMIT, "SIZE")
    return data

def main(args):
    if args == ["suite"] or (len(args)==2 and args[0]=="example"):
        from controls229 import suite, example
        return suite() if len(args)==1 else audit(*example(args[1]))
    if len(args)==3 and args[0]=="check":
        return audit(strict(read(args[1])),read(args[2]))
    raise Reject("usage: suite | example NAME | check TRUSTED_REFERENCE ARTIFACT")

if __name__=="__main__":
    try:
        print(json.dumps(main(sys.argv[1:]), ensure_ascii=False, sort_keys=True))
    except (ValueError,OSError) as exc:
        print(str(exc),file=sys.stderr); sys.exit(2)
