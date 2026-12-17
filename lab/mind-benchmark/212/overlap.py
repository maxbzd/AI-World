"""Compare only public surface text of #212 to synthetic historical #203.
Threshold is a review trigger, not a claim of semantic independence.
Run offline with #203 commit and three corpus blobs already in the git object store."""
import hashlib, json, re, subprocess, sys, unicodedata, os
from pathlib import Path
from build import ROOT, PRIOR, decode, dump, artifacts
EXPECTED={"train":("75651370f2a28c902a1083cae6ac463e521e8b4fbe58516f4a91a113f0aa24e8",960),
          "validation":("0e564b531ece03dfccdda34827cc7beaf03d817d30a81aef638a81c7816df00e",160),
          "test":("53eb4dab97c07312cc31c3395237546885987637394cb47c048e193b212b940e",256)}
def words(s):
    return re.findall(r"[^\W_]+",unicodedata.normalize("NFKC",s).casefold().replace("ё","е"))
def grams(s):
    w=words(s)
    return set(zip(w,w[1:],w[2:]))
def run():
    old=[]; old_sha={}
    for n,(h,count) in EXPECTED.items():
        b=subprocess.check_output(["git","-C",str(ROOT),"show",PRIOR+":lab/mind-free/203/data/"+n+".jsonl"],
                                  env={**os.environ,"GIT_NO_LAZY_FETCH":"1"})
        if hashlib.sha256(b).hexdigest()!=h: raise ValueError("prior hash "+n)
        decoded=[decode(s) for s in b.decode().splitlines()]
        if len(decoded)!=count: raise ValueError("count "+n)
        old.extend(decoded);old_sha[n]=h
    pools={l:[] for l in ("ru","uk")}
    for o in old: pools[o["language"]].append((o["case_id"],words(o["input"]),grams(o["input"])))
    top=[];exact=0;compared=0
    for line in artifacts()["public.jsonl"].splitlines():
        r=decode(line); w=words(r["observation"]);g=grams(r["observation"])
        best=(-1,"")
        for cid,u,h in pools[r["language"]]:
            compared+=1;exact+=int(w==u)
            val=len(g&h)/(len(g)+len(h)-len(g&h))
            best=max(best,(val,cid))
        top.append((round(best[0],6),r["case_id"],best[1]))
    flags=[x for x in top if x[0]>=0.2]
    ret=dict(comparison="same-language normalized word trigram Jaccard; pre-set 0.20 review threshold",
             source_sha=PRIOR,source_files=old_sha,prior_rows=len(old),prior_families=len({o["family_id"] for o in old}),
             new_rows=len(top),pairs_compared=compared,normalized_exact=exact,at_or_above_threshold=len(flags),
             closest=sorted(top,reverse=True)[:5],flags=flags,
             limit="Not a semantic duplicate detector; occupational themes intentionally recur. No inaccessible pretraining checked.")
    if exact or flags:raise ValueError("manual review triggered: "+dump(ret))
    return ret
if __name__=="__main__":
    result=dump(run())+"\n"; path=ROOT/"overlap.json"
    if sys.argv[1:]==["--write"]:path.write_text(result,encoding="utf-8")
    elif sys.argv[1:]!=["--check"] or path.read_text(encoding="utf-8")!=result:raise SystemExit("overlap evidence mismatch / use --check")
    print(result.strip())
