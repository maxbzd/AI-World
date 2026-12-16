"""Secondary diagnostic added after the pilot: strip all translation effects.

Does not change anyone's selected language. Map the actual localized phrases
on each page back to the exact authored dictionary keys. This is neither an
independent human review nor semantic analysis of unrestricted text.
"""
import json
import re
import sys
from itertools import combinations
from pathlib import Path

source = (Path(__file__).resolve().parents[3]/"core/src/templates/copy.rs").read_text()
rows = {key:re.findall(r'"([^"]+)"',body)
        for key,body in re.findall(r"const (\w+): Words = \[(.*?)\];",source,re.S)}
assert all(len(row)==7 for row in rows.values()) and "NOTE" in rows


def keys(plan):
    i=["uk","ru","en","pl","pt","de","ja"].index(plan["language"])
    mapping={row[i]:key for key,row in rows.items() if not key.startswith("ANGLE")}
    assert len(mapping)==sum(not k.startswith("ANGLE") for k in rows)
    found=[]
    for b in plan["payload"]["content"]["blocks"]:
        for k in ("title","text","description"):
            if k not in b:
                continue
            phrase=b[k]
            if phrase.startswith(rows["NOTE"][i]+" "):
                found.append("NOTE")
                phrase=phrase[len(rows["NOTE"][i])+1:]
            found.extend(mapping[part] for part in phrase.split(" · "))
    assert found
    return tuple(found)


def run(file):
    data=json.loads(file.read_text())
    assert len(data)==60
    result={"seed":file.name.split(".")[0]}
    for variant in "ABC":
        bodies=[keys(r[variant]) for r in data]
        result[variant]=dict(first40=sum(x==y for x,y in combinations(bodies[:40],2)),
                             peers=sum(bodies[i]==bodies[i+1] for i in range(40,60,2)))
    # A has one exact control body *per access mode*. Check all 60 title-free
    # sequences and all pair counts. Do not silently equate cards with prose.
    cards=[r["A"].get("cards",False) for r in data]
    for r,short in zip(data,cards):
        assert all(r[v].get("cards",False)==short for v in "ABC")
        control=("CARDS","DIARY","DRAW") if short else ("PLACE_Q","NOTE","PLACE_A")
        assert keys(r["A"])==control
    matched=sum(cards[i]==cards[i+1] for i in range(40,60,2))
    short=sum(cards[:40])
    assert result["A"]==dict(first40=780-short*(40-short),peers=matched)
    assert result["B"]["peers"]==matched
    result["short_first40"]=short
    result["mixed_mode_pairs"]=10-matched
    return result


if __name__=="__main__":
    if not __debug__ or len(sys.argv)<2:
        raise SystemExit("supply one or more .plans.json files, without -O")
    for arg in sys.argv[1:]:
        print(json.dumps(run(Path(arg)),separators=(",",":")))
