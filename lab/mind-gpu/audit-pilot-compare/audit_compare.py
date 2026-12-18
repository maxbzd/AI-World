"""Independent, networkless verifier of the sealed eight-case CPU comparison.
Usage: python3 -B audit_compare.py /exact/real-compare /pin/public212.jsonl [existing.gguf]
Checks archived evidence. Does not import a model, use the collector, or generate answers.
"""
import collections
import datetime as dt
import hashlib
import json
import statistics
import sys
from pathlib import Path

REG="267aebb08a01544d592f6bd37d5b3a1487ead2ecf8e606141c33b94bb606270e"
MODEL="74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"
OPEN="409936dd9ded2381cbb2c98230b07afee36111f86c8611d48ba0fc8330d8af08"
INSTRUCTION="Read the fictional observation and allowed_tools. In the resident's language state their intent, one feasible next action (or a concrete clarification), and a short reason. Never claim that an action already happened."

def strict(data):
    def mk(ps):
        out=dict(ps); assert len(out)==len(ps)
        return out
    def bad(s): raise ValueError(s)
    return json.loads(data,object_pairs_hook=mk,parse_constant=bad)
def h(data):return hashlib.sha256(data).hexdigest()
def read(p):return strict(p.read_bytes())
def canon(x):return json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()
def chunks(path):
    with path.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()
def ts(s):
    t=dt.datetime.fromisoformat(s.replace("Z","+00:00"));assert t.utcoffset()==dt.timedelta(0);return t

def main(root,public,gguf):
    evidence=root/"evidence"
    reg=root/"registration.json"; assert h(reg.read_bytes())==REG
    published=ts("2026-12-18T13:41:48Z"); raw_sealed=ts("2026-12-18T13:44:28Z"); analyzed=ts("2026-12-18T13:46:26Z")
    plan=read(reg)["plan"];lang=collections.Counter();roots=set();aliases=set()
    original=public.read_bytes();assert h(original)==OPEN
    open_cases=[strict(line) for line in original.splitlines()]
    fam=sorted({r["family_id"] for r in open_cases})[:2]
    expected=sorted([r for r in open_cases if r["family_id"] in fam],key=lambda r:r["case_id"])
    assert [q["id"] for q in plan["cases"]]==[r["case_id"] for r in expected]
    assert plan["stage"]=="open" and len(expected)==8
    manifest=(root/"original-seal.json").read_bytes()
    assert h(manifest)=="9d8e76dd48b9a9bcedd12a3b6fc610d7e1a6ebf76afc7520126adc1dc887e83b"
    seal=strict(manifest)
    assert set(seal)=={"run.json"}|{r["case_id"]+"."+ext for r in expected for ext in ("request","response","receipt")}
    for n,d in seal.items():assert h((evidence/n).read_bytes())==d,n
    a=read(evidence/"attempts.json");assert len(a)==16
    indexed={(r["case"],r["arm"]):r for r in a}
    assert len(indexed)==16 and all(r["kind"]=="primary" and r["status"]=="primary_text" for r in a)
    run=read(evidence/"run.json");assert run["mode"]=="real_cpu" and run["weight_sha256"]==MODEL and run["registration"]==REG
    assert plan["arms"]["q05"]["revision"]==MODEL
    prior=published;echo=nt=0; ms=[]
    for c,baseline in zip(plan["cases"],expected):
        case=c["id"];roots.add(c["root"]);lang[c["language"]]+=1
        assert c["root"]==baseline["family_id"] and c["language"]==baseline["language"]
        view={k:baseline[k] for k in ("observation","allowed_tools")}; assert all(c[k]==v for k,v in view.items())
        request=(evidence/(case+".request")).read_bytes();response=(evidence/(case+".response")).read_bytes()
        q=strict(request);s=strict(response);m=read(evidence/(case+".receipt"))
        prompt="<|im_start|>system\n"+INSTRUCTION+"<|im_end|>\n<|im_start|>user\n"+canon(view).decode()+"<|im_end|>\n<|im_start|>assistant\n"
        assert q=={"prompt":prompt,"n_predict":192,"temperature":0,"seed":234,"cache_prompt":False,
                   "stream":False,"stop":["<|im_end|>"]}
        assert request==canon(q) and s["prompt"]==prompt and s["truncated"] is False and s["stop_type"]=="eos"
        g=s["generation_settings"]; assert g["lora"]==[] and all(g[k]==q[k] for k in ("seed","n_predict","temperature","stream","stop"))
        assert m["case"]==case and m["registration_sha256"]==REG and m["request_sha256"]==h(request) and m["response_sha256"]==h(response)
        assert m["http"]==200 and m["outcome"]=="http"
        start,end=ts(m["start_utc"]),ts(m["end_utc"])
        assert prior<=start<end<raw_sealed<analyzed and abs((end-start).total_seconds()*1000-m["elapsed_ms"])<2
        prior=end;ms.append(m["elapsed_ms"]); aliases.add(s["model"])
        assert s["timings"]["predicted_n"]==s["tokens_predicted"]>=1
        nt+=s["tokens_predicted"]; echo+=s["content"]==view["observation"]
        assert indexed[case,"q05"]["text"]==s["content"]
        assert all(indexed[case,k]["visible_sha256"]==h(canon(view)) and indexed[case,k]["registration_sha256"]==REG
                   for k in ("q05","rules"))
    assert len(roots)==2 and lang=={"ru":4,"uk":4} and len(aliases)==1 and nt==528 and echo==3
    report=read(evidence/"report.json"); assert report["ranking"] is None and not report["launch_authorized"]
    assert all(c["decision"]=="no_data" and c["mean"] is None for r in report["comparisons"].values() for c in r.values())
    assert report["collection"]["quality_votes"]==report["collection"]["game_events"]==report["collection"]["external_model_requests"]==0
    if gguf:
        with gguf.open("rb") as f: assert f.read(4)==b"GGUF"
        assert gguf.stat().st_size==491400032 and chunks(gguf)==MODEL
    print(json.dumps({"sealed_primary_records":len(a),"local_model_originals":8,"roots":len(roots),"languages":lang,
                      "never_ranked":True,"existing_weight_rehashed":bool(gguf),"echoes":echo,"generated_tokens":nt,
                      "interval_median_ms":statistics.median(ms),"interval_max_ms":max(ms),
                      "gpu_jobs":0,"provider_calls":0,"new_generations":0},sort_keys=True))
if __name__=="__main__":
    main(Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[3]) if len(sys.argv)>3 else None)
