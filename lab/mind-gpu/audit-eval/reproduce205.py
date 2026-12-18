"""Independent offline regression reproducer. Only original public/open inputs and invented answers.
Usage: python3 -B reproduce205.py /verified/benchmark /path/to/public212.jsonl
For the initial #205 SHA only: return 1 when any contract violation is reproduced.
"""
import collections
import copy
import hashlib
import json
import sys
from pathlib import Path

def hash_bytes(data):
    return hashlib.sha256(data).hexdigest()

def reject(fn):
    try:
        fn()
    except (ValueError, KeyError, TypeError):
        return True
    return False

def audit(implementation,public_path):
    assert hash_bytes((implementation/"bench.py").read_bytes())=="72687c8d45b1a7f9ac03628c77b05ad5b504cd2773e0f5f6ff027119e95920ed"
    assert hash_bytes((implementation/"panel.py").read_bytes())=="a6b51b75940f3100fa09a5b39e9c8f44c062d7e50896f078fe6a764357b6bf8e"
    data=public_path.read_bytes()
    assert hash_bytes(data)=="409936dd9ded2381cbb2c98230b07afee36111f86c8611d48ba0fc8330d8af08"
    sys.path.insert(0,str(implementation))
    import bench as b, example as e, panel as p
    s,rs=e.data()
    totals=collections.Counter();families=set(); cases=set();seen_wire=0
    for line in data.splitlines():
        obj=json.loads(line);cases.add(obj["case_id"]); families.add(obj["family_id"])
        totals[obj["language"]]+=1
        expected=json.dumps({"observation":obj["observation"],"allowed_tools":obj["allowed_tools"]},sort_keys=True,ensure_ascii=False,separators=(",",":"))
        for arm in s["arms"].values():
            wire=b.make_wire(arm,obj); body=wire["body"]
            if "input" in body: wire_input=body["input"];instruction=body["instructions"]
            elif "contents" in body: wire_input=body["contents"][0]["parts"][0]["text"];instruction=body["systemInstruction"]["parts"][0]["text"]
            elif "messages" in body: wire_input=body["messages"][0]["content"];instruction=body["system"]
            else: wire_input=body["visible_json"];instruction=body["instruction"]
            assert expected==wire_input and instruction==b.P["instruction"] and wire["transport"]=="disabled"
            assert list(sorted(json.loads(wire_input)))==["allowed_tools","observation"]
            seen_wire+=1
    assert len(cases)==192 and len(families)==48 and totals=={"ru":96,"uk":96} and seen_wire==1152
    summary=b.report(s,rs,[])
    assert summary["flow"]["own"]["primary"]=={"error":2} and summary["flow"]["own"]["fallback"]==2
    assert summary["comparisons"]["own minus rules"]["all/intent"]["mean"] is None
    modified=copy.deepcopy(rs);modified[0]["text"]="Not an output of the pre-registered deterministic implementation."
    assert b.controls(b.raw(b.view(s["cases"][0])))!=modified[0]["text"]
    substitution_rejected=reject(lambda:b.ledger(s,modified,[]))
    keys,packets=p.packets(s,rs)
    for pack in packets:
        assert all(set(k)=={"ticket","visible","original","rubric","vote"} for k in pack)
    def ballots(vs):return [{t:v for t in key} for key,v in zip(keys,vs)]
    assert p.bind(s,rs,keys,ballots([False,True,None]))==[] # unresolved disagreement
    assert p.bind(s,rs,keys,ballots([None,True,None]))==[] # missing primary
    skip_rejected=reject(lambda:p.bind(s,rs,keys,ballots([None,True,False])))
    alt=copy.deepcopy(s);alt["judges"]=["new1","new2","new3"];alt["cases"][0]["root"]="another-root"
    assert b.h(b.freeze(s))!=b.h(b.freeze(alt))
    grades=p.bind(s,rs,keys,ballots([True,True,None]))
    assert len(grades)==8
    replay_rejected=reject(lambda:b.ledger(alt,rs,grades))
    old=b.h(b.freeze(s));p.RUBRIC["intent"]="Is the original answer unrelated to the resident's goal?"
    new=b.h(b.freeze(s));rubric_reaches_panel=any(x["rubric"]==p.RUBRIC["intent"] for x in p.packets(s,rs)[1][0])
    assert rubric_reaches_panel
    return {"unique_public_inputs":len(cases),"language":dict(totals),"public_families":len(families),"identical_body_projections":seen_wire,
            "fallback_in_primary_quality":False,"unknown_scored_as_failure":False,
            "gates":{"substitute_rules_text_rejected":substitution_rejected,"changed_plan_rejected":replay_rejected,
                     "rubric_change_invalidates_registration":old!=new,"adjudicator_on_missing_primary_rejected":skip_rejected}}
if __name__=="__main__":
    out=audit(Path(sys.argv[1]).resolve(),Path(sys.argv[2]));print(json.dumps(out,sort_keys=True))
    sys.exit(0 if all(out["gates"].values()) else 1)
