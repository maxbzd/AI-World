"""Repeat detector for paired samples. Runs offline on the actual wire payloads."""
from collections import Counter
from itertools import combinations
import json
from pathlib import Path
import re
import sys

def words(value):
    # Keep CJK letters meaningful even without word separators.
    return re.findall(r"[ぁ-ヿ一-鿿]|[^\W\d_ぁ-ヿ一-鿿]+", value.casefold())

def features(plan):
    page = plan["payload"]["content"]
    blocks = page["blocks"]
    parts = [tuple(words(b[k])) for b in blocks
             for k in ("text", "title", "description") if k in b]
    return (tuple(b["kind"] for b in blocks), tuple(t for p in parts for t in p),
            tuple(words(page["title"])), parts)

def report(plans, pairs):
    data = [features(p) for p in plans]
    repeats = [sum(data[a][i] == data[b][i] for a,b in pairs) for i in range(3)]
    fragments = Counter(t for *_,parts in data for t in parts)
    jaccard = []
    for a,b in pairs:
        x,y = set(data[a][1]), set(data[b][1])
        jaccard.append(len(x & y) / len(x | y))
    return dict(zip(("structure","text","title"), repeats),
        comparisons=len(pairs), word_overlap=round(sum(jaccard)/len(pairs),4),
        repeated_fragments=sum(n-1 for n in fragments.values()), fragments=fragments.total(),
        structures=len({t[0] for t in data}))

def run(file):
    rows = json.loads(file.read_text())
    assert len({r["id"] for r in rows}) == len(rows) == 60
    for i in range(40,60,2):
        assert rows[i]["profession"] and rows[i]["profession"] == rows[i+1]["profession"]
    result = {"seed":file.name.split(".")[0]}
    for key in "ABC":
        plans = [r[key] for r in rows]
        result[key] = dict(first40=report(plans[:40],list(combinations(range(40),2))),
                           peers=report(plans[40:],[(i,i+1) for i in range(0,20,2)]))
    result["cards"] = sum(bool(p.get("cards")) for p in plans)
    result["language"] = Counter(p["language"] for p in plans)
    result["primary"] = Counter(p["goals"][0] for p in plans)
    result["mixed"] = sum(len(p["goals"]) > 1 for p in plans)
    # Negative sensitivity proof: same prose and structure; different title and id.
    control = json.loads(json.dumps(plans[0]))
    control["payload"]["content"]["title"] = "test"
    for b in control["payload"]["content"]["blocks"]:
        if b["kind"] == "contacts":
            b["resident_id"] += 1
    probe = report([plans[0],control], [(0,1)])
    assert probe["structure"] == probe["text"] == 1 and not probe["title"]
    return result

if __name__ == "__main__":
    if not __debug__ or len(sys.argv) < 2:
        raise SystemExit("run without -O; supply plans.json files")
    for path in sys.argv[1:]:
        print(json.dumps(run(Path(path)), ensure_ascii=False, separators=(",",":")))
