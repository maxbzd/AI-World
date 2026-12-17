"""Offline, bounded LoRA pilot. Importing this module performs no I/O."""
import gc
import hashlib
import json
import math
import os
import random
import re
import time
import zipfile
from pathlib import Path
from dataclasses import dataclass, asdict
from importlib.metadata import version
from tempfile import TemporaryDirectory, NamedTemporaryFile

REV = "cdbee75f17c01a7cc42f958dc650907174af0554"
MODEL = "Qwen/Qwen3-4B-Instruct-2507"
SYSTEM = ('Choose a feasible next step in the language of the situation. Return exactly one JSON '
          'object with intent, first_step, rationale (strings), abstain (boolean). No analysis.')
PINS = dict(torch="2.6.0", transformers="4.53.2", peft="0.16.0", accelerate="1.8.1", safetensors="0.5.3")
FILES = ("train.jsonl", "validation.jsonl", "train_targets.jsonl")
KEYS = {"intent", "first_step", "rationale", "abstain"}


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def canon(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def digest(b):
    return hashlib.sha256(b).hexdigest()


def entry(data):
    need(type(data) is dict and set(data) == KEYS and type(data["abstain"]) is bool
         and all(isinstance(data[k], str) and data[k].strip() and len(data[k]) <= 2000 for k in KEYS-{"abstain"}), "invalid answer")
    return data


def dataset_from(data_dir, revision, expected):
    """Trusted revision/digests supplied by the audited caller, never from test data."""
    need(re.fullmatch("[0-9a-f]{40}", revision) and set(expected) == set(FILES), "data pins")
    contents = {}
    for name in FILES:
        f = Path(data_dir) / name
        need(not f.is_symlink() and f.is_file() and f.stat().st_size <= 16*1024**2, "data file")
        raw = f.read_bytes()
        need(digest(raw) == expected[name], "data digest")
        contents[name] = [json.loads(s) for s in raw.decode("utf8").splitlines()]
    train, val, targets = (contents[n] for n in FILES)
    seen, families = set(), set()
    for split, rows in (("train", train), ("validation", val)):
        need(len(rows) > 0, "empty split")
        for row in rows:
            need(isinstance(row["case_id"], str) and row["case_id"] not in seen and row["case_id"], "duplicate id")
            seen.add(row["case_id"])
            need(row["split"] == split and isinstance(row["input"], str) and row["input"].strip(), "bad split/input")
            need(isinstance(row["family_id"], str) and row["family_id"], "family")
            if split == "train":
                families.add(row["family_id"])
            else:
                need(row["family_id"] not in families, "family leakage")
    answers = {t["case_id"]:entry(t["output"]) for t in targets if set(t) == {"case_id","output"}}
    need(len(answers) == len(targets) and set(answers) == {t["case_id"] for t in train}, "unaligned train targets")
    # Do not pass privileged fields to the optimizer.
    return dict(train=[(t["input"], answers[t["case_id"]]) for t in train], validation=val,
                data_revision=revision, hashes=dict(expected))


def prefix(tok, text):
    return tok.apply_chat_template([dict(role="system", content=SYSTEM),dict(role="user",content=text)],
                                   tokenize=True, add_generation_prompt=True, enable_thinking=False)


def encode(tok, text, target, limit):
    p = prefix(tok,text)
    a = tok.encode(canon(entry(target)).decode(), add_special_tokens=False) + [tok.eos_token_id]
    # Never discard context or supervise truncated/missing answers.
    need(len(p)>0 and len(a)>1 and len(p)+len(a)<=limit, "answer/context exceeds sequence budget")
    return p+a, [-100]*len(p)+a


@dataclass(frozen=True)
class Config:
    fixture: bool = False
    steps: int = 3
    accum: int = 4
    seq: int = 512
    max_new: int = 96
    eval_count: int = 8
    seconds: int = 300
    seed: int = 202
    lr: float = 0.0002
    rank: int = 4


def check_config(c):
    for name, lo, hi in [("steps",1,32),("accum",1,16),("seq",16,1024),("max_new",1,96),
                         ("eval_count",1,40),("seconds",1,900),("rank",1,16),("seed",0,2**31-1)]:
        n = getattr(c,name)
        need(type(n) is int and lo <= n <= hi, name)
    need(type(c.fixture) is bool and 0 < c.lr <= .01, "config")


def atomic_json(path, data):
    raw = canon(data)
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())
    os.replace(f.name,path)


def make_4b_factory(folder, spec, verify_weights):
    """Trusted verify_weights from #202. Only canonical pinned #202 baseline manifest."""
    need(digest(canon(spec))=="9755b95d508dc152e95abe326f2b8e2aa9cea46b4a3cea2f8f9e5e6405b221a0",
         "unknown #202 model manifest")
    folder=Path(folder)
    def fresh():
        import torch
        need(torch.cuda.is_available(), "no GPU")
        dtype=torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
        need(dtype==torch.bfloat16 or torch.cuda.get_device_capability(0)>=(7,0),"no supported precision")
        need(torch.cuda.mem_get_info(0)[0]>=10*2**30, "insufficient GPU0 memory")
        verify_weights(folder,spec)
        from transformers import AutoTokenizer,AutoModelForCausalLM
        kw=dict(local_files_only=True,trust_remote_code=False)
        tok=AutoTokenizer.from_pretrained(folder,**kw)
        model=AutoModelForCausalLM.from_pretrained(folder,**kw,use_safetensors=True,
                        torch_dtype=dtype,device_map={"":0}).eval()
        return model,tok
    return fresh


def run(factory, dataset, out_dir, config, rule_fn, score_fn, *, resume=False, pause_after=None):
    """One local job in a private run directory. score_fn(row, output) -> #203 structured verdict (number [0,1] for fixture only).
    Caller owns 4B snapshot verification, exact revision staging and outer quota watchdog.
    On a budget exception a checkpoint may exist, never accept an unverified adapter.
    """
    c = config
    check_config(c)
    if pause_after is not None:
        need(type(pause_after) is int and 0<pause_after<c.steps, "pause step")
    for k,v in PINS.items():
        need(version(k).split("+")[0]==v, "package pin: "+k)
    import torch
    from peft import get_peft_model, LoraConfig, PeftModel
    for key in ("HF_HUB_OFFLINE","TRANSFORMERS_OFFLINE","HF_HUB_DISABLE_TELEMETRY","DO_NOT_TRACK"):
        os.environ[key]="1"
    dest=Path(out_dir)
    dest.mkdir(parents=True,exist_ok=True)
    ck=dest/"checkpoint.pt"
    need(not (dest/"adapter.zip").exists() and not (dest/"fixture-adapter.zip").exists(), "output already completed")
    need(resume == ck.is_file() and not ck.is_symlink(), "resume/checkpoint mismatch")
    if not resume:
        need(not any(dest.iterdir()), "fresh run directory required")
    start=time.perf_counter()
    def budget():
        if time.perf_counter()-start >= c.seconds:
            raise TimeoutError("local budget (not a server timeout)")
    rev="synthetic-random-qwen3-v1" if c.fixture else REV
    plan = dict(config=asdict(c), model_revision=rev,data_revision=dataset["data_revision"], hashes=dataset["hashes"])
    fingerprint=digest(canon(plan))
    torch.manual_seed(c.seed)
    if not c.fixture:
        need(torch.cuda.is_available(), "4B requires a verified single GPU")
    mdl,tok=factory()
    device=next(mdl.parameters()).device
    need((device.type=="cpu" and c.fixture) or (not c.fixture and device.type=="cuda" and device.index==0
         and all(p.device==device for p in mdl.parameters())), "wrong device")
    need(mdl.config.model_type=="qwen3","architecture")
    dtype=next(mdl.parameters()).dtype
    need(c.fixture or (dtype==torch.bfloat16 and torch.cuda.is_bf16_supported()) or
         (dtype==torch.float16 and torch.cuda.get_device_capability(0)>=(7,0)), "unsupported precision")
    if not c.fixture:
        torch.cuda.reset_peak_memory_stats(0)
    train_order=list(range(len(dataset["train"])))
    rng=random.Random(c.seed)
    rng.shuffle(train_order)
    seqs=[encode(tok,*dataset["train"][i],c.seq) for i in train_order]
    # Fixed interleaved language sample; no looking at scores to select inputs.
    groups={}
    for row in dataset["validation"]:
        groups.setdefault(row["language"],[]).append(row)
    for group in groups.values(): rng.shuffle(group)
    cases=[]
    while len(cases)<min(c.eval_count,len(dataset["validation"])):
        for lang in sorted(groups):
            if groups[lang] and len(cases)<c.eval_count: cases.append(groups[lang].pop())

    journal=dest/("attempts-resume.jsonl" if resume else "attempts.jsonl")
    def evaluate(model,kind):
        model.eval()
        rows=[]
        for row in cases:
            budget()
            t=time.perf_counter()
            out=None; status="ok"; score=0.; flags=[]; rubric_status="invalid"
            try:
                if kind=="rules":
                    ans=rule_fn(row["input"])
                else:
                    x=prefix(tok,row["input"])
                    need(0<len(x)<=1024,"eval context")
                    x=torch.tensor([x],device=device)
                    with torch.inference_mode():
                        y=model.generate(x,attention_mask=torch.ones_like(x),do_sample=False,
                                         max_new_tokens=c.max_new,pad_token_id=tok.eos_token_id)
                    ans=json.loads(tok.decode(y[0,x.shape[1]:],skip_special_tokens=True))
                out=entry(ans)

            except (RuntimeError,MemoryError) as err:
                failure="oom" if isinstance(err,MemoryError) or "out of memory" in str(err).lower() else "inference_error"
                with journal.open("ab") as f:
                    f.write(canon(dict(case_id=row["case_id"],method=kind,model_revision=rev,seed=c.seed,
                                latency_ms=round((time.perf_counter()-t)*1000),status=failure,output=None))+b"\n")
                raise
            except (UnicodeDecodeError,ValueError):
                status="invalid_output"; out=None; score=0.
            if status=="ok":
                judgement=score_fn(row,out)
                if isinstance(judgement,dict):
                    need(type(judgement.get("pass")) is bool and judgement.get("status") in
                         ("scored","unresolved","invalid"),"bad rubric")
                    rubric_status=judgement["status"]
                    flags=judgement.get("flags",[])
                    need(isinstance(flags,list) and all(isinstance(f,str) for f in flags),"bad rubric flags")
                    score=float(judgement["pass"])
                else:
                    need(c.fixture,"production requires full #203 judgement")
                    score=float(judgement)
                    rubric_status="fixture"
                need(math.isfinite(score) and 0<=score<=1,"bad score")
            rows.append(dict(case_id=row["case_id"],method=kind,model_revision="rules:"+dataset["data_revision"] if kind=="rules" else rev,
                             seed=c.seed,latency_ms=round((time.perf_counter()-t)*1000),status=status,output=out,score=score,
                             flags=flags,rubric_status=rubric_status))
            with journal.open("ab") as f: f.write(canon(rows[-1])+b"\n")
        return rows
    rows=evaluate(mdl,"rules")+evaluate(mdl,"base")
    atomic_json(dest/"baseline.json", rows)
    cfg=LoraConfig(task_type="CAUSAL_LM",r=c.rank,lora_alpha=2*c.rank,lora_dropout=0.,bias="none",target_modules=["q_proj","v_proj"])
    mdl=get_peft_model(mdl,cfg)
    params={n:p for n,p in mdl.named_parameters() if p.requires_grad}
    need(params and all(".lora_" in n for n in params),"not adapter-only")
    def adapter_sig():
        return digest(b"".join(p.detach().float().cpu().contiguous().numpy().tobytes() for p in params.values()))
    init=adapter_sig()
    opt=torch.optim.AdamW(params.values(),lr=c.lr,weight_decay=0.)
    scaler=torch.amp.GradScaler("cuda",enabled=(device.type=="cuda" and dtype==torch.float16))
    step=0; timings=[]; losses=[]
    if resume:
        s=torch.load(ck,weights_only=True,map_location="cpu")
        need(s["fingerprint"]==fingerprint and set(s["adapter"])==set(params),"checkpoint identity")
        with torch.no_grad():
            for k,p in params.items(): p.copy_(s["adapter"][k])
        opt.load_state_dict(s["optimizer"]); scaler.load_state_dict(s["scaler"])
        step=s["step"]; timings=s["timings"]; losses=s["losses"]
        need(0<step<=c.steps and len(timings)==len(losses)==step,"checkpoint step")
        pilot=dict(completed_steps=step,estimated_seconds_remaining=sum(timings)/step*(c.steps-step),
                   cuda_peak_allocated_bytes=s.get("peak_bytes"))
        start-=s["spent"]
        del s
        budget()
    mdl.train()
    loss=None
    for i in range(step,c.steps):
        budget()
        tick=time.perf_counter(); opt.zero_grad(set_to_none=True)
        loss_total=0.
        for j in range(c.accum):
            budget()
            ids,labels=seqs[(i*c.accum+j)%len(seqs)]
            x=torch.tensor([ids],device=device)
            with torch.autocast(device.type,dtype=dtype,enabled=(device.type=="cuda")):
                loss=mdl(input_ids=x,attention_mask=torch.ones_like(x),labels=torch.tensor([labels],device=device),use_cache=False).loss
            need(torch.isfinite(loss).item(),"nonfinite loss")
            scaler.scale(loss/c.accum).backward()
            loss_total+=loss.detach().item()/c.accum
        scaler.unscale_(opt)
        torch.nn.utils.clip_grad_norm_(params.values(),1.,error_if_nonfinite=True)
        scaler.step(opt); scaler.update()
        if device.type=="cuda": torch.cuda.synchronize(0)
        timings.append(time.perf_counter()-tick); losses.append(loss_total)
        tmp=dest/"checkpoint.tmp"
        torch.save(dict(fingerprint=fingerprint,step=i+1,timings=timings,losses=losses,
                        peak_bytes=torch.cuda.max_memory_allocated(0) if device.type=="cuda" else None,
                        spent=time.perf_counter()-start,adapter={k:p.detach().cpu() for k,p in params.items()},
                        optimizer=opt.state_dict(),scaler=scaler.state_dict()),tmp)
        os.replace(tmp,ck)
        pilot=dict(completed_steps=i+1,estimated_seconds_remaining=sum(timings)/len(timings)*(c.steps-i-1),
                   cuda_peak_allocated_bytes=torch.cuda.max_memory_allocated(0) if device.type=="cuda" else None)
        atomic_json(dest/"progress.json",pilot)
        if time.perf_counter()-start+pilot["estimated_seconds_remaining"]>c.seconds:
            raise TimeoutError("projected training budget")
        if i+1==pause_after: return dict(state="paused",**pilot)
    need(adapter_sig()!=init,"adapter did not change")
    rows+=evaluate(mdl,"adapter")
    probe=torch.tensor([prefix(tok,cases[0]["input"])],device=device)
    mdl.eval()
    def logits(m):
        with torch.inference_mode():
            return m(input_ids=probe,use_cache=False).logits[0,-1].float().cpu().clone()
    gold=logits(mdl)
    with mdl.disable_adapter():
        bare=logits(mdl)
    delta=(gold-bare).abs().max().item()
    need(math.isfinite(delta) and delta>0, "adapter has no effect")
    with TemporaryDirectory(dir=dest) as td:
        root=Path(td)
        mdl.save_pretrained(root,safe_serialization=True,save_embedding_layers=False)
        names=["adapter_config.json","adapter_model.safetensors"]
        meta=json.loads((root/names[0]).read_text())
        meta.update(base_model_name_or_path="local-fixture" if c.fixture else MODEL,revision=rev)
        atomic_json(root/names[0],meta)
        del mdl,opt,params,scaler,loss
        gc.collect()
        if device.type=="cuda": torch.cuda.empty_cache()
        budget()
        manifest=dict(**plan,base_model="local-fixture" if c.fixture else MODEL,
                      tokenizer_revision=rev,license="synthetic-test-only" if c.fixture else "Apache-2.0",
                      packages={k:version(k) for k in PINS},dtype=str(dtype),trainable_adapter_only=True,
                      limits="CPU fixture is not a 4B result; no independent test or blind rating.",
                      files={n:digest((root/n).read_bytes()) for n in names})
        atomic_json(root/"manifest.json",manifest)
        out=dest/("fixture-adapter.zip" if c.fixture else "adapter.zip")
        tmp=dest/"adapter.tmp"
        with zipfile.ZipFile(tmp,"w",compression=zipfile.ZIP_DEFLATED) as z:
            for name in names+["manifest.json"]: z.write(root/name,name)
        # Verify the serialized archive itself. Restore only known, hashed members.
        exported=root/"reloaded"
        exported.mkdir()
        with zipfile.ZipFile(tmp,"r") as z:
            need(z.namelist()==names+["manifest.json"] and json.loads(z.read("manifest.json"))==manifest,
                 "archive manifest")
            for name in names:
                raw=z.read(name)
                need(digest(raw)==manifest["files"][name],"archive checksum")
                (exported/name).write_bytes(raw)
        clean,tok2=factory()
        need(prefix(tok2,cases[0]["input"])==probe[0].tolist(), "tokenizer changed")
        torch.testing.assert_close(logits(clean),bare,rtol=0,atol=0)
        restored=PeftModel.from_pretrained(clean,exported,is_trainable=False,local_files_only=True).eval()
        torch.testing.assert_close(logits(restored),gold,rtol=0,atol=0)
        budget()
        report=dict(state="complete",profile="cpu_fixture" if c.fixture else "4b_lora",rows=rows,
                    step_losses=losses,step_seconds=timings,logit_max_change=delta,reload_exact=True,
                    average_score={m:sum(r["score"] for r in rows if r["method"]==m)/len(cases)
                                   for m in ("rules","base","adapter")},**pilot)
        paired={(r["method"],r["case_id"]):r for r in rows}
        report["new_flags"]=[dict(case_id=row["case_id"],compared_to=ref,flag=flag)
                             for row in cases for ref in ("rules","base")
                             for flag in sorted(set(paired["adapter",row["case_id"]]["flags"])-
                                                set(paired[ref,row["case_id"]]["flags"]))]
        report["recommendation"]="do_not_deploy"
        atomic_json(dest/"training-report.json",report)
        os.replace(tmp,out)
    return report
