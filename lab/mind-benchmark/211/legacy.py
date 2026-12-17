"""Adapt pinned OPEN pilot snapshots as legacy views, never fabricate sufficient v2 evidence."""
import argparse
from pathlib import Path
import hashlib
import json
from bench211 import HERE, need, read, decode, digest, check, schema, schema_answer

def canonical(x):
    return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"))

def convert(source,root):
    pins=decode(read(HERE/"legacy-pins.json").decode())
    provenance={}
    def blob(name):
        pin=pins[source+"/"+name]
        raw=read(root/name)
        sha=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
        need(sha==pin["blob"],"not pinned Git blob")
        provenance[name]={**pin,"sha256":digest(raw)}
        return raw
    out={"kind":"legacy_replay","source":source,"provenance":provenance,"v2_denominator":None,
         "eligible_for_new_comparison":False,"external_calls":0}
    if source=="203":
        raw=blob("quick.jsonl")
        pub=[];oracle=[]
        for r in map(decode,raw.decode().splitlines()):
            # Preserve historical answer-rich IDs privately. Do not present them to the model.
            cid="c-"+digest((pins["203/quick.jsonl"]["commit"]+r["case_id"]).encode())[:24]
            public=dict(case_id=cid,family_id="f-"+digest(r["family_id"].encode())[:24],
                        variant="legacy",language=r["language"],split="legacy",world_ref="legacy-no-world",
                        observation=r["input"],allowed_tools=[])
            check(schema("public"),public);pub.append(public)
            oracle.append(dict(case_id=cid,legacy_case_id=r["case_id"],legacy_family_id=r["family_id"],
                               split=r["split"],constraints=r["constraints"],rubric=r["rubric"]))
        # Separate views: old rubric cannot honestly be cast to a new paired oracle.
        return dict(out,public=pub,legacy_oracle=oracle)
    r=decode(blob("evidence.json" if source=="204" else "report.json").decode())
    if source=="207":
        summary=blob("summary.csv")
        need(summary==b"method,status,count\nrules,ok,3\n" and digest(summary)==r["summary_sha256"],"CSV mismatch")
        need(r["paid_calls"]==r["cloud_submissions"]==r["real_model_calls"]==0 and
             r["state"]=="smoke_complete" and r["mode"]=="smoke" and r["planned_rows"]==3 and
             {(x["case_id"],x["seed"]) for x in r["rows"]}=={(c,202) for c in ("smoke-ru","smoke-uk","smoke-stop")},
             "not historical smoke")
        provenance["parser_contract"]=pins["207/parser"]
    else:
        need(r["profile"]=="cpu_fixture" and r["state"]=="complete","not pinned tiny fixture")
    attempts=[]
    for i,row in enumerate(r["rows"]):
        ok=row["status"]=="ok"
        if ok: check(schema_answer(),row["output"])
        else: need(row["output"] is None, "unexpected unsuccessful output")
        # raw output, pre-run plan and most execution context do not exist in these exports.
        attempts.append(dict(source_index=i,actor="rules" if row["method"]=="rules" else "real_model",
                             environment="lab",lineage="fixture",original=row,raw_output=None))
    return dict(out,attempts=attempts,new_v2_attempts=0,archive_state=r["state"],launch_authorization=False)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",choices=["203","204","207"]);p.add_argument("folder",type=Path)
    p.add_argument("view",choices=["summary","public","legacy_oracle","attempts"],default="summary",nargs="?")
    a=p.parse_args()
    try:
        result=convert(a.source,a.folder)
        if a.view=="summary":
            for k in ("public","legacy_oracle","attempts"):
                if k in result: result[k+"_count"]=len(result.pop(k))
            print(canonical(result))
        else:
            need(a.view in result,"view unavailable")
            for row in result[a.view]: print(canonical(row))
    except (ValueError,KeyError,OSError,TypeError,RecursionError) as e: p.exit(2,f"refused: {e}\n")
