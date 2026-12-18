"""Cross-screen the *public source* of #210 (not its private or any closed test)."""
import argparse
from pathlib import Path
import json
import corpus as c

PINS = {"stories.tsv":"13d671be0b90cfefa337fc7d4436307dfaadd1e805c5b2108daa190386d44f6a",
        "more.tsv":"4f7f1e4e64dfead2aa74f65c3d08e7e44696c296e8e10fb0a0f12bb99d838d3e",
        "contrasts.tsv":"31bb42e25ddb103f84ce839d1b9429286119fd00c7df17b6152857c7bb297c07"}
def compare(folder):
    legacy=[]
    for name,sha in PINS.items():
        raw=(folder/name).read_bytes()
        c.require(c.digest(raw)==sha,"wrong public source SHA-256: "+name)
        for line in raw.decode().splitlines():
            if not line or line.startswith("#"): continue
            fs=line.split("|")
            if name=="contrasts.tsv":
                c.require(len(fs)==9, "public contrast schema")
                legacy.append(("contrast/"+fs[0]+"/"+fs[1],fs[2],fs[6]))
            else:
                c.require(len(fs)==12,"public narrative schema")
                legacy.append((fs[1],fs[2]," ".join(fs[i] for i in (4,6,8,10))))
    ranked=[];hard=0
    for r in c.read_stories():
        for lid,scene,actions in legacy:
            a=c.sim(c.shingles(r["scene"]),c.shingles(scene))
            b=max(c.sim(c.shingles(x["action"]),c.shingles(actions)) for x in r["branches"])
            hard+=int(a>=.6 or b>=.6)
            ranked.append((round(max(a,b),6),r["id"],lid))
    return {"legacy_sha":"9340350649847699e55991dfde364b8c8b67452f",
        "legacy_story_rows":sum(not x[0].startswith("contrast/") for x in legacy),
        "legacy_contrast_rows":sum(x[0].startswith("contrast/") for x in legacy),
        "comparisons":len(ranked),"threshold":.6,"candidate_pairs":hard,
        "lexical_only_top_five":sorted(ranked,reverse=True)[:5],
        "closed_exam_access":False,"semantic_separation_certified":False}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("public_210_directory",type=Path)
    result=compare(p.parse_args().public_210_directory)
    print(c.canonical(result))
    if result["candidate_pairs"]: raise SystemExit(1)
