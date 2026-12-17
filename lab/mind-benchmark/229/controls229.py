"""Public manufactured controls only. No final alias or secret test material."""
import copy
import json
from audit229 import HERE, Reject, audit, canon, require, sha, strict

def base():
    family={"id":"f","split":"dev","origin":"orig-7","text":"Repair the painted lamp before the evening show.","snapshot":sha(b"fictional lamp stage")}
    tr={"run":"run229","receipt":{"run":"run229","package":sha(b"pinned toy"),"issue":"receipt-1"},
        "train_ancestors":["orig-0"],"train_texts":["Check the timetable before the bus leaves the depot."],
        "train_snapshots":[sha(b"fictional bus depot")],"dev_lineage":{"f":"orig-7"},
        "dev_provenance":{"f":[family["text"],family["snapshot"]]},
        "excluded_markers":["rubric-mauve","toy-model-zeta","metadata-badge"],
        "plan":[],"events":{}}
    e={"run":"run229","receipt":copy.deepcopy(tr["receipt"]),"admission":False,"families":[family],
       "rows":[],"summary":{"ok":2,"timeout":1,"abstained":1}}
    for arm in ("left","right"):
        for index,lang in enumerate(("ru","uk")):
            w="copy-"+arm
            fid=w+"-"+lang
            fact=("У лампы нет ручки." if lang=="ru" else "У лампи немає ручки.")
            tr["events"][fid]={"tick":3,"world":w,"text":fact}
            tr["events"][fid+"-later"]={"tick":7,"world":w,"text":"A second lamp arrives."}
            p={"run":"run229","case":"case-"+lang,"arm":arm,"repeat":0,"seed":229,
               "family":"f","world":w,"before":family["snapshot"],"at":3,"fact_refs":[fid],"tools":["inspect","ask"]}
            tr["plan"].append(p)
            status=("ok" if arm=="left" else ("timeout" if index==0 else "abstained"))
            answer={"intent":"Inspect lamp","first_step":"Look at repair list","rationale":"No handle.","abstain":False}
            if status=="abstained":
                answer={"intent":"З'ясувати","first_step":"Запитати майстра","rationale":"Бракує інформації","abstain":True}
            if status=="timeout":answer=None
            row={k:copy.deepcopy(p[k]) for k in ("run","case","arm","repeat","seed","family","world","before","fact_refs")}
            row.update(source="fixture",view={"observation":fact,"allowed_tools":["inspect","ask"]},status=status,output=answer)
            p["terminal_receipt"]=[status, sha(canon(answer))]
            e["rows"].append(row)
    return tr,e

def encoded(tr,e):
    raw=canon(e);tr["artifact_sha256"]=sha(raw)
    return tr,raw

def example(s):
    tr,e=base()
    rows=e["rows"];x=rows[0];f=e["families"][0];v=x["view"]
    if s=="empty_success": x["output"]=None
    elif s=="answer_type": x["output"]["abstain"]=0
    elif s=="substituted_bytes":
        tr,raw=encoded(tr,e);return tr,raw+b"\n"
    elif s=="foreign_receipt":e["receipt"]["issue"]="prior-run"
    elif s=="dropped_failure":rows.pop(2);del e["summary"]["timeout"]
    elif s=="foreign_world":x["world"]=rows[-1]["world"]
    elif s=="duplicated_attempt":rows.append(copy.deepcopy(x))
    elif s=="fabricated_case":x["case"]="unplanned"
    elif s=="family_alias":f["origin"]=tr["train_ancestors"][0]
    elif s=="family_paraphrase":f["text"]="Check the timetable before the bus leaves our depot."
    elif s=="reused_world_snapshot":f["snapshot"]=tr["train_snapshots"][0]
    elif s=="unpaired_worlds":rows[-1]["before"]=sha(b"different original snapshot")
    elif s=="hidden_key_field":v["answer_key"]="open-sentinel"
    elif s=="key_in_text":v["observation"]+=" RÚBRIC rubric_mauve rubric-mauve"
    elif s=="model_name_in_menu":v["allowed_tools"].append("Toy-Model-Zeta")
    elif s=="future_in_observation":
        fid=x["fact_refs"][0]+"-later";x["fact_refs"].append(fid);v["observation"]+=" "+tr["events"][fid]["text"]
    elif s=="unexpected_fact":x["fact_refs"].append("not-in-world-log")
    elif s=="benchmark_id_in_view":v["observation"]+=" [case-ru]"
    elif s=="metadata_hint":v["observation"]+=" metadata-badge"
    elif s=="fallback_credit":x["source"]="backup"
    elif s=="relabelled_status":e["summary"]={"ok":4}
    elif s=="shifted_seed":x["seed"]+=1
    elif s=="removed_arm":del rows[2:];e["summary"]={"ok":2}
    elif s=="false_cloud_admission":e["admission"]=True
    elif s in ("duplicate_json_member","nonfinite_number"):
        raw=canon(e)
        raw=(b'{"admission":false,'+raw[1:] if s=="duplicate_json_member" else raw.replace(b'"seed":229', b'"seed":NaN',1))
        tr["artifact_sha256"]=sha(raw);return tr,raw
    elif s=="honest_mixed_outcomes":pass
    elif s=="shuffled_rows_same_result":rows.reverse()
    elif s=="same_start_between_arms":
        # Distinct branch world IDs; same initial snapshot across arms is *required*, not split leakage.
        tr["train_snapshots"].append(sha(b"same world name, distinct contents"))
        rows[:]=rows[2:]+rows[:2]
    elif s=="valid_bilingual_abstention":
        rows[1]["status"]="abstained";rows[1]["output"]=copy.deepcopy(rows[-1]["output"])
        tr["plan"][1]["terminal_receipt"]=["abstained",sha(canon(rows[1]["output"]))]
        e["summary"]["abstained"]+=1;e["summary"]["ok"]-=1
    else:raise ValueError("unknown control")
    return encoded(tr,e)

def suite():
    plan=strict((HERE/"audit-plan.json").read_bytes())
    neg={};pos={}
    for name,expected in plan["negative"].items():
        try:audit(*example(name))
        except Reject as err:
            if str(err)!=expected:raise ValueError(f"{name}: expected {expected}, got {err}")
            neg[name]=str(err)
        else:raise ValueError(f"{name}: incorrect acceptance")
    for name in plan["positive"]:
        result=audit(*example(name))
        require(result["launch_authorization"] is False and result["planned"]==4 and
                sum(result["status_counts"].values())==4 and result["model_quality"] is None,"POSITIVE")
        pos[name]=result
    return {"negative":neg,"positive":pos,"external_jobs":0,"closed_exam":False}
