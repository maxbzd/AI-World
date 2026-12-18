"""Sealed four-step CUDA pilot. Standard-library commands never contact a provider.
Use python -I -B. In this release 'run' is unconditionally disabled.
"""
import argparse
import hashlib
import json
import math
import os
import re
import secrets
import sys
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRAINER = "21730ee4d3318ddb57cdc2b218486d1d69246d4f"
DATA = "9340350649847699e55991dfde364b8c8b67452f"
MODEL = "7ae557604adf67be50417f59c2c2f167def9a775"
PAUSE_EXIT = 75
BASE_IMAGE = "pytorch/pytorch@sha256:77f17f843507062875ce8be2a6f76aa6aa3df7f9ef1e31d9d7432f4b0f563dee"
# This is NOT a sample permit. Only a separately reviewed release may pin a real
# private operator control envelope and a final image. No CLI/env substitution.
APPROVED_CONTROL_SHA256 = None
APPROVED_FINAL_IMAGE = None
INPUTS = {"manifest.json":"32ba0c0144ad273e9d20f07062a25b24523640dad0a534c99de0414e38fe99de",
          "train.jsonl":"200aec4cfdbcb8c9fb4e78ff30779e0e568bfb1ce933a2b2da8ca8a09a0bf413",
          "validation.jsonl":"11bf757886e35d64622c6f1ffa07b9db176504e727cf8cf1172084ca85cf8436"}
SRC = {"contract.py":"777e8acd55e8259fe15cb6d98f2b5dd143077108c222e2eaa0a0807231ca6c9d",
       "worker.py":"3dcfa3576fb47d8f73e2bbb0fb92ec5553ad756f540b2ae816b66dc7abdc7f53",
       "prepare.py":"8d693b16121e888bd73c5cbcae9316ebb82683e0c9c178c6241e626393113949",
       "code_proof.py":"614cfaa42e069a94942fb3e4718350b5782dcc8577d9a0f883a9634aae525d6e",
       "requirements.txt":"7f65db9130fa1814ca5de4b133a6dd9c89e1f01ff88c9b6776a6852acc3a9a2d",
       "profiles.json":"d6397d37d29b2b5e4dfd579157cff8d368deadf6bc2a79aed4bc7801904e8285"}
def need(v, message):
    if not v: raise ValueError(message)

def sha(b): return hashlib.sha256(b).hexdigest()

def checked(p, pin, limit):
    need(not p.is_symlink() and p.is_file() and 0 < p.stat().st_size <= limit,"missing/linked/oversize: "+p.name)
    b=p.read_bytes()
    need(sha(b)==pin,"SHA256 mismatch: "+p.name)
    return b

def loader(src):
    need(src.is_dir() and not src.is_symlink(),"invalid trainer directory")
    return {n:checked(src/n,h,1024**2) for n,h in SRC.items()}

def module(name, blob, path):
    m=types.ModuleType(name); m.__file__=str(path)
    sys.modules[name]=m
    exec(compile(blob,str(path),"exec"),m.__dict__)
    return m

def parts(src, blobs):
    # Never put lab, current directory, data or model snapshot on the import path.
    c=module("contract",blobs["contract.py"],src/"contract.py")
    cp=module("code_proof",blobs["code_proof.py"],src/"code_proof.py")
    prep=module("prepare",instrument_supervisor(blobs["prepare.py"]),src/"prepare.py")
    prep.classify_child_exit=classify_child_exit
    return c,cp,prep

def classify_child_exit(exitcode,complete,resume):
    """Called under the pinned supervisor's lock after joining the actual process."""
    need(type(exitcode) is int and type(resume) is bool,"worker exit status unavailable")
    if not resume:
        need(exitcode==PAUSE_EXIT and not complete.parent.exists() and not complete.parent.is_symlink(),
             f"first segment did not deliberately pause (worker exit {exitcode})")
        return {"status":"checkpoint_pause","exitcode":exitcode}
    need(exitcode==0 and complete.is_file() and not complete.is_symlink(),
         f"second segment did not complete (worker exit {exitcode})")
    return None

def instrument_supervisor(blob):
    """Expose the OS exit status rather than inferring a pause from an error string."""
    need(sha(blob)==SRC["prepare.py"],"supervisor pin")
    source=blob.decode()
    anchor='        need(proc.exitcode==0 and complete.is_file(), "GPU worker did not complete; no valid export")'
    need(source.count(anchor)==1,"supervisor instrumentation anchor")
    source=source.replace(anchor,
        '        paused = classify_child_exit(proc.exitcode, complete, a.resume)\n'
        '        if paused is not None: return paused')
    compile(source,"<sealed-206-supervisor>","exec")
    return source.encode()

def instrument(blob):
    """Small fail-closed overlay on exact upstream source. Never modify its checkout."""
    need(sha(blob)==SRC["worker.py"],"worker pin")
    source=blob.decode()
    for anchor,replacement in [
      ("def run(a, plan, deadline):","def run(a, plan, deadline, observer):"),
      ("        del st\n    while step", "        del st\n        observer.restored(step, h, runtime)\n    while step"),
      ("        budget();m.train();opt.zero_grad(set_to_none=True)",
       "        budget();observer.start(torch,step+1);m.train();opt.zero_grad(set_to_none=True)"),
      ("        checkpoint(step)\n    tuned", """        observer.optimized(torch)
        checkpoint(step)
        observer.committed(torch,step,batch,loadjson(progress),runtime)
    tuned""")]:
        need(source.count(anchor)==1,"instrumentation anchor")
        source=source.replace(anchor,replacement)
    compile(source,"<sealed-206-worker>","exec")
    return source.encode()

def input_counts(data, src, blobs):
    c,_,_=parts(src,blobs)
    for n,h in INPUTS.items(): checked(data/n,h,128*1024**2)
    rows,h=c.verify_data(data)
    need([len(rows[s]) for s in ("train","validation")]==[23264,8152],"split counts")
    plan=c.recipe("0.5B","qlora",4,1800,8,TRAINER,rows,h)
    need(plan["base_model"]=={"repo_id":"Qwen/Qwen2.5-0.5B-Instruct","revision":MODEL},"model")
    sample={s:sorted(rows[s],key=lambda r:hashlib.sha256(("1701:"+r["case_id"]).encode()).digest())[:n]
            for s,n in (("train",32),("validation",8))}
    ids={k:sha(("\n".join(r["case_id"] for r in v)+"\n").encode()) for k,v in sample.items()}
    need(ids=={"train":"508e14c00d2fa744145e6d5eff2a6eb4f9e4989a7737e9b62a8dabaeccd3f748","validation":"bbad3f17bbd5ddb200aea66025355f98f8a7dbafedd6a61e03367fcc9264a192"},"pilot case order drift")
    return plan,sample,ids

def mount_ro(path):
    return bool(os.statvfs(path).f_flag & os.ST_RDONLY)

def clockcheck(deadline):
    need(time.time()<deadline,"original allocation deadline expired")

class Observation:
    """Callbacks only after a real pinned worker reaches a training instruction."""
    def __init__(self,c,out,nonce,resume,deadline):
        self.c,self.out,self.nonce,self.resume,self.deadline=c,out,nonce,resume,deadline
        self.expected=3 if resume else 1
    def restored(self,step,h,runtime):
        ptr=self.c.loadjson(self.out/"stage-two.json")
        need(self.resume and step==2 and ptr==dict(checkpoint=h,step=2,nonce=self.nonce,runtime=runtime),"resume did not restore the saved second step")
        self.c.save(self.out/"restored.json",ptr)
    def start(self,t,step):
        need(self.expected==step and (not self.resume or (self.out/"restored.json").is_file()),"unexpected start step")
        clockcheck(self.deadline)
        t.cuda.synchronize(0); self.start_ns=time.monotonic_ns()
    def optimized(self,t):
        t.cuda.synchronize(0);self.optimized_ns=time.monotonic_ns()
        need(self.optimized_ns>self.start_ns,"timer resolution")
    def committed(self,t,step,batch,ptr,runtime):
        clockcheck(self.deadline)
        need(ptr["step"]==self.expected==step and len(batch)==8,"step sequence/batch")
        n=sum(len(x) for _,x,_ in batch); response=sum(sum(v!=-100 for v in y[1:]) for _,_,y in batch)
        row=dict(step=step,nonce=self.nonce,segment=2 if self.resume else 1,
                 input_tokens=n,response_tokens=response,train_ns=self.optimized_ns-self.start_ns,
                 step_ns=time.monotonic_ns()-self.start_ns,peak_allocated=t.cuda.max_memory_allocated(0),
                 peak_reserved=t.cuda.max_memory_reserved(0),checkpoint=ptr["sha256"])
        dest=self.out/("step-%d.json"%step);need(not dest.exists(),"duplicate step receipt")
        self.c.save(dest,row)
        self.expected+=1
        if step==2:
            need(not self.resume,"unexpected duplicate pause")
            self.c.save(self.out/"stage-two.json",dict(checkpoint=ptr["sha256"],step=2,nonce=self.nonce,runtime=runtime))
            # Only after checkpoint() has atomically saved optimizer, scaler, RNG and adapter.
            raise SystemExit(PAUSE_EXIT)

def cuda_child(a,plan,deadline):
    blobs=loader(a.src); c,_,_=parts(a.src,blobs)
    m=module("pilot_worker206",instrument(blobs["worker.py"]),a.src/"worker.py")
    m.run(a,plan,deadline,Observation(c,a.out,a.nonce,a.resume,deadline))

def preflight(a):
    blobs=loader(a.src)
    model=json.loads(blobs["profiles.json"])["0.5B"]
    plan,sample,ids=input_counts(a.data,a.src,blobs)
    c=sys.modules["contract"]
    out=dict(status="prepared_not_run",trainer_sha=TRAINER,dataset_sha=DATA,model=plan["base_model"],
             operator_base_image=BASE_IMAGE,approved_final_image=APPROVED_FINAL_IMAGE,source=sha(instrument(blobs["worker.py"])),
             supervisor_overlay_sha256=sha(instrument_supervisor(blobs["prepare.py"])),
             plan=plan,case_ids_sha256=ids,snapshot_bytes=sum(x["size"] for x in model["files"].values()),
             train_rows=32,dev_rows=8,authorized_gpu_seconds=0,cloud_submissions=0)
    if a.tokenizer:
        names={"tokenizer_config.json","tokenizer.json"}
        need({x.name for x in a.tokenizer.iterdir()}==names and not a.tokenizer.is_symlink(),"tokenizer allowlist")
        for n in names:
            p=a.tokenizer/n; meta=model["files"][n];c.regular(p,meta["size"])
            need(p.stat().st_size==meta["size"] and c.filehash(p,meta["algorithm"])==meta["digest"],"tokenizer pin "+n)
        os.environ.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1",TOKENIZERS_PARALLELISM="false")
        from importlib.metadata import version
        need(version("transformers")=="4.53.2" and version("tokenizers")=="0.21.2","tokenizer runtime")
        from transformers import AutoTokenizer
        tok=AutoTokenizer.from_pretrained(str(a.tokenizer),local_files_only=True,trust_remote_code=False)
        counts={}
        for s,rs in sample.items():
            encoded=[c.encode(tok,r) for r in rs]
            counts[s]=dict(rows=len(rs),input_tokens=sum(len(x) for x,y in encoded),max_input=max(len(x) for x,y in encoded),
                           response_tokens=sum(sum(v!=-100 for v in y[1:]) for x,y in encoded))
        out["tokenizer_only"]=counts
    return out

def checked_control(a,c,plan,blobs):
    need(APPROVED_CONTROL_SHA256 is not None and APPROVED_FINAL_IMAGE is not None,"disabled: no reviewed owner permit or final image")
    need(sys.flags.isolated and sys.dont_write_bytecode and os.geteuid()!=0,"isolated, unprivileged runtime required")
    need(re.fullmatch(r"[^\s@]+@sha256:[0-9a-f]{64}",APPROVED_FINAL_IMAGE),"final image digest")
    need(all(p is not None and mount_ro(p) for p in (a.control,a.permit,a.src,a.snapshot,a.data,a.code_proof,HERE)),"operator inputs and executable must have read-only mounts")
    need(not a.out.exists(),"one single-use private run; do not resubmit on ambiguity")
    meta=c.strict(checked(a.control,APPROVED_CONTROL_SHA256,16384))
    need(set(meta)=={"run_permit","provider_deadline_unix","image","derived_worker_sha256","derived_supervisor_sha256","provider_job_ref","egress_disabled","retry_limit","external_cost_cap_usd"},"control fields")
    need(meta["image"]==APPROVED_FINAL_IMAGE and meta["derived_worker_sha256"]==sha(instrument(blobs["worker.py"]))
         and meta["derived_supervisor_sha256"]==sha(instrument_supervisor(blobs["prepare.py"]))
         and meta["egress_disabled"] is True and type(meta["retry_limit"]) is int and meta["retry_limit"]==0
         and type(meta["external_cost_cap_usd"]) is int and meta["external_cost_cap_usd"]==0
         and isinstance(meta["provider_job_ref"],str) and meta["provider_job_ref"].strip(),"operator attestation")
    p=c.loadjson(a.permit)
    need(meta["run_permit"]==sha(a.permit.read_bytes()),"trainer permit binding")
    intent=c.permit(plan,p)
    need(type(meta["provider_deadline_unix"]) is int and intent["deadline_unix"]==meta["provider_deadline_unix"],"unaligned external kill deadline")
    clockcheck(intent["deadline_unix"])
    return intent["deadline_unix"]

def aggregate(c,out,plan,nonce):
    manifest=c.loadjson(out/"export"/"artifact_manifest.json")
    metrics=c.loadjson(out/"export"/"metrics.json")
    need(manifest["recipe_sha256"]==plan["recipe_sha256"] and manifest["measurements"]["status"]=="verified_local_run"
         and manifest["code_sha"]==TRAINER and metrics["optimizer_steps"]==4 and metrics["reloaded"]==metrics["tuned"]
         and metrics["disabled"]==metrics["baseline"] and metrics["probe_linf"]>0,"unverified adapter")
    files=manifest["files"]; need(len(files)==3 and {f["name"] for f in files}=={"metrics.json","adapter_config.json","adapter_model.safetensors"},"manifest allowlist")
    for f in files:
        p=out/"export"/f["name"];c.regular(p,128*1024**2)
        need(c.filehash(p)==f["sha256"] and p.stat().st_size==f["size_bytes"],"export drift")
    s=[c.loadjson(out/("step-%d.json"%i)) for i in range(1,5)]
    resume=c.loadjson(out/"restored.json")
    need(c.loadjson(out/"stage-two.json")==resume and resume["nonce"]==nonce and resume["step"]==2 and resume["runtime"]==metrics["runtime"]
         and resume["checkpoint"]==s[1]["checkpoint"],"unverified restart")
    for i,r in enumerate(s,1):
        need(r["step"]==i and r["segment"]==(1 if i<=2 else 2) and r["nonce"]==nonce and c.hexstr(r["checkpoint"],64)
             and type(r["train_ns"]) is int and r["step_ns"]>=r["train_ns"]>0 and 0<r["response_tokens"]<=r["input_tokens"]<=8192
             and 0<r["peak_allocated"]<=r["peak_reserved"]<=4*1024**3,"invalid CUDA evidence")
    # Conditional extrapolation, not authorization. Only same dataset, sequence distribution,
    # GPU/dtype/optimizer/accum, no contention; 4 points cannot define a confidence interval.
    need(sum(r["input_tokens"] for r in s)==14044 and sum(r["response_tokens"] for r in s)==3451 and
         metrics["tuned"]["response_tokens"]==869,"measured batch does not match sealed tokenization")
    seconds=[r["step_ns"]/1e9 for r in s]
    steps=math.ceil(plan["train_count"]/8)
    return dict(scope="observed_single_allocation_split_2_plus_2",steps=s,base_model=plan["base_model"],
                trainer_sha=TRAINER,recipe_sha256=plan["recipe_sha256"],restored_after=2,reload_checked=True,
                adapter_sha256=c.filehash(out/"export"/"adapter_model.safetensors"),
                runtime=metrics["runtime"],metrics_sha256=c.filehash(out/"export"/"metrics.json"),
                total_window_elapsed_seconds=metrics["wall_seconds_since_start"],
                peak_torch_reserved=max([metrics["peak_vram_reserved_bytes"]]+[r["peak_reserved"] for r in s]),
                peak_torch_allocated=max(r["peak_allocated"] for r in s),
                observed_train_input_tokens_per_second=sum(r["input_tokens"] for r in s)/(sum(r["train_ns"] for r in s)/1e9),
                one_epoch_train_only=dict(steps=steps,seconds_at_mean=steps*sum(seconds)/4,
                    optimistic_observed_step_seconds=steps*min(seconds),pessimistic_observed_step_seconds=steps*max(seconds)),
                excludes=["provisioning","teardown","validation","future length shift","non-PyTorch VRAM"],
                provider_billing_measured=False,quality_claim=False)

def run_segments(a,plan,profile,prep,c,deadline):
    paused=prep.execute(a,plan,profile)
    need(paused=={"status":"checkpoint_pause","exitcode":PAUSE_EXIT},"missing confirmed deliberate pause")
    clockcheck(deadline)
    mark=c.loadjson(a.out/"stage-two.json");ptr=c.loadjson(a.out/"checkpoint.json")
    step=c.loadjson(a.out/"step-2.json");base=c.loadjson(a.out/"baseline.json")
    checkpoint=ptr["sha256"]
    need(c.hexstr(checkpoint,64) and ptr=={"sha256":checkpoint,"step":2}
         and type(ptr["step"]) is int and type(mark["step"]) is int and type(step["step"]) is int
         and mark==dict(step=2,checkpoint=checkpoint,nonce=a.nonce,runtime=base["runtime"])
         and isinstance(mark["runtime"],dict) and bool(mark["runtime"])
         and step["nonce"]==a.nonce and step["step"]==2 and step["segment"]==1 and step["checkpoint"]==checkpoint
         and all(not (a.out/n).exists() and not (a.out/n).is_symlink()
                 for n in ("export","step-3.json","step-4.json","restored.json")),"invalid deliberate pause marker")
    file=a.out/(checkpoint+".pt")
    c.regular(file,192*1024**2)
    need(c.filehash(file)==checkpoint,"checkpoint corruption before resume")
    clockcheck(deadline)
    a.resume=True
    prep.execute(a,plan,profile)

def run(a):
    # Before parsing any operator path, loading CUDA, reserving space or instantiating a client.
    need(APPROVED_CONTROL_SHA256 is not None and APPROVED_FINAL_IMAGE is not None,"disabled: prepare only; no permit, no cloud or GPU submission")
    blobs=loader(a.src);plan,_,_=input_counts(a.data,a.src,blobs)
    c,cp,prep=parts(a.src,blobs)
    deadline=checked_control(a,c,plan,blobs)
    cp.verify(c.loadjson(a.code_proof,4*1024**2),TRAINER)
    a.nonce=secrets.token_hex(16);a.resume=False
    a.size,a.mode,a.steps,a.seconds,a.validation_n,a.code_sha="0.5B","qlora",4,1800,8,TRAINER
    prep.child=cuda_child
    profile=c.loadjson(a.src/"profiles.json")[a.size]
    run_segments(a,plan,profile,prep,c,deadline)
    result=aggregate(c,a.out,plan,a.nonce)
    result.update(overlay_source_sha256=sha(instrument(blobs["worker.py"])), launcher_sha256=sha(Path(__file__).read_bytes()),
                  supervisor_overlay_sha256=sha(instrument_supervisor(blobs["prepare.py"])), checkpoint_pause_exitcode=PAUSE_EXIT,
                  final_image=APPROVED_FINAL_IMAGE, operator_control_sha256=APPROVED_CONTROL_SHA256,
                  stop_unix=deadline, dataset_commit=DATA, base_image=BASE_IMAGE)
    clockcheck(deadline)
    c.save(a.out/"pilot-receipt.private.json",result)
    return dict(status="verified_local_cuda_pilot",private_receipt=True)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="cmd",required=True)
    pre=sub.add_parser("preflight");pre.add_argument("--src",required=True,type=Path);pre.add_argument("--data",required=True,type=Path);pre.add_argument("--tokenizer",type=Path)
    invoke=sub.add_parser("run")
    for f in ["src","data","snapshot","out","control","permit","code-proof"]: invoke.add_argument("--"+f,type=Path)
    a=p.parse_args(argv)
    try:
        print(json.dumps(preflight(a) if a.cmd=="preflight" else run(a),ensure_ascii=False,sort_keys=True));return 0
    except (ValueError,OSError,RuntimeError,TypeError,KeyError,ImportError) as e:
        print("refused: "+str(e),file=sys.stderr);return 2

if __name__=="__main__": raise SystemExit(main())
