"""Diagnostic against the one frozen PUBLIC development file. Will not decode another input."""
import collections
import json
import sys
from pathlib import Path
import bench as b
import example as ex

def audit(data):
    b.need(b.digest(data)=="409936dd9ded2381cbb2c98230b07afee36111f86c8611d48ba0fc8330d8af08","not the frozen public-only #212 input")
    rows=[b.parse(line) for line in data.splitlines()]
    specs=ex.spec()["arms"]
    languages=collections.Counter(); uses=collections.Counter(); keys=set();families=set()
    for old in rows:
        b.exact(old,"allowed_tools case_id family_id language observation split variant world_ref")
        b.need(old["split"]=="dev" and old["case_id"] not in keys,"not distinct open dev")
        keys.add(old["case_id"]);families.add(old["family_id"]);languages[old["language"]]+=1
        v=b.view(old); payload=b.raw(v).decode(); expected=b.h(v)
        for arm in specs.values():
            w=b.make_wire(arm,old);body=w["body"]
            actual=body.get("visible_json") or body.get("input")
            if actual is None and "messages" in body: actual=body["messages"][0]["content"]
            if actual is None: actual=body["contents"][0]["parts"][0]["text"]
            b.need(actual==payload and w["visible_sha256"]==expected and w["transport"]=="disabled","wire changed observation")
            uses[arm["mode"]]+=1
        b.need(bool(b.controls(payload)),"rules rejected ordinary observation")
    return {"stage":"open-input-compatibility-only","open_cases":len(keys),"families":len(families),"languages":dict(languages),
            "matching_envelopes":dict(uses),"rules_parse_errors":0,"model_inferences":0,"external_submissions":0,"quality_score":None}
if __name__=="__main__":
    print(json.dumps(audit(Path(sys.argv[1]).read_bytes()),sort_keys=True))
