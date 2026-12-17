"""Offline, noninteractive runtime. Default smoke needs only Python's standard library."""
import csv
import fcntl
import hashlib
import importlib.metadata as metadata
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PINS = {"torch": "2.6.0", "transformers": "4.53.2", "accelerate": "1.8.1",
        "safetensors": "0.5.3", "bitsandbytes": "0.46.1", "peft": "0.16.0"}
MAX_NEW = 96
SEED = 202
MODES = ("smoke", "baseline", "baseline8", "train")
SHAPE = {"intent", "first_step", "rationale", "abstain"}

def enc(x):
    return (json.dumps(x, ensure_ascii=False, sort_keys=True, allow_nan=False)+"\n").encode()

def sha(value):
    return hashlib.sha256(value).hexdigest()

def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp=Path(f.name)
        try:
            f.write(data); f.flush(); os.fsync(f.fileno())
            os.replace(tmp,path)
        finally:
            tmp.unlink(missing_ok=True)

def version(name):
    try: return metadata.version(name)
    except metadata.PackageNotFoundError: return None

def machine(root):
    devices=[]
    if shutil.which("nvidia-smi"):
        try:
            rows=subprocess.check_output(["nvidia-smi","--query-gpu=index,name,driver_version,memory.free,memory.total,compute_cap","--format=csv,noheader,nounits"],timeout=5,text=True)
            for line in rows.splitlines():
                idx,name,driver,free,total,cap = [s.strip() for s in line.split(",")]
                devices.append(dict(index=int(idx),name=name,driver=driver,free_mib=int(free),
                        total_mib=int(total),compute_cap=cap,fp16=float(cap)>=5.3,bf16=float(cap)>=8))
        except (ValueError, OSError, subprocess.SubprocessError):
            devices=None
    return {"python":sys.version.split()[0],"packages":{p:version(p) for p in PINS},
            "gpus":devices, "free_disk_bytes":shutil.disk_usage(root).free,
            "cuda_build":None, "cuda_checked":False}

def validate_output(d):
    if (type(d) is not dict or set(d)!=SHAPE or type(d["abstain"]) is not bool
        or not all(type(d[k]) is str and d[k].strip() and len(d[k])<=2000 for k in SHAPE-{"abstain"})):
        raise ValueError("invalid_output")
    return d

def rule(s):
    if "глин" in s:
        v=("Заняться керамикой","Подготовить глину дома","Есть свободный вечер",False)
    elif "сестр" in s:
        v=("Побути із сестрою","Подзвонити сестрі","Автобус уже не їде",False)
    else:
        v=("Уточнить планы","Спросить о деталях","Пока недостаточно сведений",True)
    return dict(zip(("intent","first_step","rationale","abstain"),v))

def prompt(visible):
    return [{"role":"system","content":'Choose a feasible next step in the language of the situation. Return exactly one JSON object with intent, first_step, rationale (strings), abstain (boolean). No analysis.'},
            {"role":"user","content":visible}]

class Blocked(Exception):
    pass

def verify_weights(folder, spec):
    if folder.is_symlink() or not folder.is_dir(): raise Blocked("missing_offline_weights")
    # Fresh read-only staging directory, not a general HF cache. No executable extras.
    if set(p.name for p in folder.iterdir())!=set(spec["files"]): raise Blocked("snapshot_file_set")
    for name,meta in spec["files"].items():
        p=folder/name
        if p.is_symlink() or not p.is_file() or p.stat().st_size!=meta["size"]: raise Blocked("snapshot_size_or_link")
        d=meta["digest"]
        h=hashlib.sha256() if len(d)==64 else hashlib.sha1(b"blob "+str(meta["size"]).encode()+b"\0")
        with p.open("rb") as f:
            for b in iter(lambda:f.read(2**20), b""): h.update(b)
        if h.hexdigest()!=d: raise Blocked("snapshot_digest")

def open_model(mode, spec, env):
    offline_pins({k:v for k,v in PINS.items() if k!="peft" and (k!="bitsandbytes" or mode=="baseline8")},env)
    import torch
    env.update(cuda_build=torch.version.cuda, cuda_checked=True)
    if not torch.cuda.is_available(): raise Blocked("no_gpu")
    free,total=torch.cuda.mem_get_info(0)
    env.update(device_zero_free_bytes=free, device_zero_total_bytes=total)
    if free<(8 if mode=="baseline8" else 10)*2**30: raise Blocked("insufficient_device_zero_memory")
    folder=model_path(spec)
    verify_weights(folder,spec)
    from transformers import AutoTokenizer,AutoModelForCausalLM,BitsAndBytesConfig
    common=dict(local_files_only=True,trust_remote_code=False)
    dtype=torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    kwargs=dict(device_map={"":0},use_safetensors=True,torch_dtype=dtype)
    if mode=="baseline8":
        kwargs.update(quantization_config=BitsAndBytesConfig(load_in_4bit=True,bnb_4bit_compute_dtype=dtype,bnb_4bit_quant_type="nf4"))
    tok=AutoTokenizer.from_pretrained(folder,**common)
    model=AutoModelForCausalLM.from_pretrained(folder,**kwargs,**common).eval()
    torch.manual_seed(SEED)
    def infer(visible):
        batch=tok.apply_chat_template(prompt(visible), tokenize=True, return_tensors="pt",
                    enable_thinking=False, add_generation_prompt=True).to("cuda:0")
        if batch.shape[1]>1024: raise Blocked("input_limit")
        with torch.inference_mode(): output=model.generate(batch,attention_mask=torch.ones_like(batch),max_new_tokens=MAX_NEW,
                do_sample=False,pad_token_id=tok.eos_token_id)
        text=tok.decode(output[0,batch.shape[1]:],skip_special_tokens=True)
        # Do not strip prose or discard failed attempts.
        return validate_output(json.loads(text))
    return infer

def row(c, method, rev, status, output=None, ms=0):
    return dict(case_id=c["case_id"],method=method,model_revision=rev,seed=SEED,
                latency_ms=ms,status=status,output=output)

def validate_resume(rows, plan):
    if not isinstance(rows,list) or len(rows)>len(plan): raise ValueError("checkpoint_length")
    for r,(case,method,rev) in zip(rows,plan):
        if set(r)!=set(row(case,method,rev,"ok")) or (r["case_id"],r["method"],r["model_revision"],r["seed"])!=(case["case_id"],method,rev,SEED): raise ValueError("checkpoint_order")
        if type(r["latency_ms"]) is not int or not 0<=r["latency_ms"] or r["status"] not in ("ok","invalid_output","inference_error","oom","time_budget"): raise ValueError("checkpoint_status")
        if r["status"]=="ok": validate_output(r["output"])
        elif r["output"] is not None: raise ValueError("checkpoint_invalid_success")

def run_notebook(cases, models, provenance):
    mode=os.environ.get("MIND_MODE","smoke"); run_id=os.environ.get("MIND_RUN_ID","local-smoke")
    if mode not in MODES or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",run_id): raise ValueError("invalid_config")
    base=Path(os.environ.get("MIND_OUTPUT_DIR", "/kaggle/working" if Path("/kaggle/working").is_dir() else "/content" if Path("/content").is_dir() else "."))
    base.mkdir(exist_ok=True,parents=True)
    for name in ("report.json","summary.csv",".mind-checkpoint.json",".mind.lock","adapter.zip"):
        if (base/name).is_symlink(): raise ValueError("symlink_at_output")
    with (base/".mind.lock").open("a+") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        return run_locked(base,run_id,mode,cases,models,provenance)

def run_locked(base,run_id,mode,cases,models,provenance):
    started=time.monotonic(); env=machine(base)
    pack=load_component("pack203") if mode.startswith("baseline") else None
    if pack:
        cases=data_rows("quick.jsonl")
    if (not cases or len({c["case_id"] for c in cases})!=len(cases)
        or any(set(c)!={"case_id","family_id","split","language","input","constraints","rubric"}
               or not isinstance(c["input"],str) or not c["input"].strip() for c in cases)):
        raise ValueError("invalid_case_set")
    spec=models.get(mode,models["baseline"])
    rev="fixture-rules-v1" if mode=="smoke" else spec["revision"]
    rules_revision="rules:"+provenance["components"]["203"] if pack else "fixture-rules-v1"
    plan=[(c,m,(rules_revision if m=="rules" else rev))
          for m in (("rules","base") if pack else ("rules",) if mode=="smoke" else ()) for c in cases]
    stamp=sha(enc([provenance,run_id,mode,rev,cases,MAX_NEW,SEED]))
    cp=base/".mind-checkpoint.json"; rp=base/"report.json"; sp=base/"summary.csv"
    ad=base/"adapter.zip"
    if ad.exists() and (mode!="train" or not cp.exists()):
        raise ValueError("unexpected_adapter_in_working_directory")
    rows=[]
    if cp.exists():
        past=json.loads(cp.read_bytes()); payload=past["payload"]
        if past["digest"]!=sha(enc(payload)) or payload["stamp"]!=stamp: raise ValueError("checkpoint_corrupt_or_other_run")
        rows=payload["rows"]
        validate_resume(rows,plan)
    elif rp.exists() or sp.exists(): raise ValueError("foreign_outputs")
    def save():
        payload={"stamp":stamp,"rows":rows}
        atomic(cp,enc({"payload":payload,"digest":sha(enc(payload))}))
    save()
    # Never leave a stale completion marker while rewriting the pair of outputs.
    rp.unlink(missing_ok=True)
    infer=None; error=None; metrics={}; state=None; adapter=None; planned=len(plan); base_times=[r["latency_ms"]/1000 for r in rows if r["method"]=="base"]
    try:
        if mode=="train":
            planned=24  # train204 evaluates 8 validation cases, in three methods
            if ad.exists(): ad.unlink()  # reconstruct only from a validated private result
            rows,state,error,planned,metrics,adapter=train_job(base,run_id,spec,provenance,env)
        for i,(c,m,r) in enumerate(plan[len(rows):],len(rows)):
            elapsed=time.monotonic()-started
            if m=="base" and (elapsed>=120 or base_times and elapsed+max(base_times)*(len(plan)-i)>120):
                raise Blocked("estimated_time_exceeds_local_preflight")
            if m=="base" and infer is None:
                infer=open_model(mode,spec,env)
                if time.monotonic()-started>=120: raise Blocked("preflight_time_exceeds_budget")
            t=time.monotonic()
            try:
                value=validate_output((pack.rules if pack else rule)(c["input"]) if m=="rules" else infer(c["input"])); status="ok"
            except Blocked: raise
            except (ValueError, TypeError): value=None; status="invalid_output"
            except (MemoryError,RuntimeError) as e:
                value=None; status="oom" if isinstance(e,MemoryError) or "out of memory" in str(e).lower() else "inference_error"
            latency=round((time.monotonic()-t)*1000); rows.append(row(c,m,r,status,value,latency)); save()
            if m=="base": base_times.append(latency/1000)
            if status=="oom": raise Blocked("oom_during_inference")
    except Blocked as e: error=str(e)
    except (OSError,ImportError,RuntimeError,MemoryError,ValueError) as e:
        error="preflight_or_backend_"+type(e).__name__
    if pack: metrics=metrics_for(pack,cases,rows,("rules","base"))
    if state is None:
        state="blocked" if error else "incomplete" if any(r["status"]!="ok" for r in rows) else "smoke_complete" if mode=="smoke" else "baseline_complete"
    counts={}
    for r in rows:
        key=(r["method"],r["status"]); counts[key]=counts.get(key,0)+1
    f=io.StringIO(newline=""); writer=csv.writer(f,lineterminator="\n")
    writer.writerow(["method","status","count"]);writer.writerows([*k,n] for k,n in sorted(counts.items()))
    summary=f.getvalue().encode(); atomic(sp,summary)
    report=dict(schema_version=1,run_id=run_id,mode=mode,state=state,reason=error,rows=rows,model_revision=rev,
                provenance=provenance,
                inputs_kind={"smoke":"synthetic_format_fixtures_not_203","baseline":"synthetic_203_quick",
                             "baseline8":"synthetic_203_quick","train":"synthetic_203_train_and_validation"}[mode],
                environment=env,metrics=metrics,adapter_sha256=sha(adapter) if adapter else None,
                planned_rows=planned,real_model_calls=sum(r["method"] in ("base","adapter") for r in rows),
                paid_calls=0,cloud_submissions=0,summary_sha256=sha(summary))
    if adapter: atomic(ad,adapter)
    atomic(rp,enc(report))
    print(json.dumps({k:report[k] for k in ("run_id","mode","state","reason","real_model_calls")},ensure_ascii=False))
    return state
