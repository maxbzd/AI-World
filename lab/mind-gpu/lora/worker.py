"""Production GPU backend. No standalone command. Never contacts a cloud provider or model hub."""
import contextlib
import gc
import hashlib
import importlib.metadata as md
import math
import os
import shutil
import struct
import time
from pathlib import Path

from contract import (ACCUM, GIB, HERE, SEED, artifact, canon, encode, filehash, hexstr, loadjson,
                      need, number, peft_config, recipe, regular, save, verify_data, verify_snapshot)


def run(a, plan, deadline):
    os.umask(0o077)
    os.environ.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1",
                      TOKENIZERS_PARALLELISM="false",CUBLAS_WORKSPACE_CONFIG=":4096:8")
    for line in (HERE/"requirements.txt").read_text().splitlines():
        if not line.strip() or line.startswith("#"): continue
        package, version=line.split("==")
        need(md.version(package).split("+")[0]==version, "runtime pin: "+package)
    import torch
    from peft import LoraConfig, PeftModel, get_peft_model, prepare_model_for_kbit_training
    from safetensors.torch import save_file
    from peft.utils.save_and_load import get_peft_model_state_dict
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    need(torch.cuda.is_available() and torch.cuda.device_count()==1,"exactly one visible CUDA GPU required")
    prop=torch.cuda.get_device_properties(0)
    need((prop.major,prop.minor)>=(7,0),"supported single CUDA GPU required")
    dtype=torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    profile=loadjson(HERE/"profiles.json")[a.size]
    vram_cap=profile["vram_gib"][a.mode]*GIB
    free,total=torch.cuda.mem_get_info(0)
    need(free>=vram_cap and vram_cap<=total, "insufficient free GPU memory")
    torch.cuda.set_per_process_memory_fraction(vram_cap/total,0)
    torch.manual_seed(SEED); torch.cuda.manual_seed_all(SEED)
    torch.use_deterministic_algorithms(True)
    torch.backends.cuda.matmul.allow_tf32=False
    torch.backends.cudnn.allow_tf32=False
    torch.backends.cudnn.benchmark=False
    runtime={"device":prop.name,"capability":[prop.major,prop.minor],"cuda":torch.version.cuda,
             "torch":str(torch.__version__),"dtype":str(dtype),"cudnn":torch.backends.cudnn.version(),
             "driver":Path("/proc/driver/nvidia/version").read_text().splitlines()[0]
                      if Path("/proc/driver/nvidia/version").exists() else None}
    need(runtime["driver"],"missing NVIDIA driver identity; cannot bind exact resume")
    def budget():
        need(time.time()<deadline,"wall budget")
        need(shutil.disk_usage(a.out).free>=GIB and torch.cuda.memory_reserved(0)<=vram_cap,"resource cap")
    budget()
    verify_snapshot(a.snapshot,profile)
    data, hashes=verify_data(a.data)
    need(recipe(a.size,a.mode,a.steps,a.seconds,a.validation_n,a.code_sha,data,hashes)==plan,"worker input drift")
    tok=AutoTokenizer.from_pretrained(str(a.snapshot),local_files_only=True,trust_remote_code=False)
    order=lambda rows:sorted(rows,key=lambda r:hashlib.sha256((str(SEED)+":"+r["case_id"]).encode()).digest())
    ntrain=len(data["train"])
    used=min(ntrain,ACCUM*plan["steps"])
    # Explicit bounded subset, deterministic and independent of file ordering. No silent truncation/drop.
    def get_rows(split,n):
        result=[]
        for r in order(data[split])[:n]:
            budget()
            x,y=encode(tok,r)
            result.append((r["case_id"], x, y))
        return result
    train=get_rows("train",used)
    validation=get_rows("validation",plan["validation_n"])
    del data
    def base():
        budget()
        kw={}
        if a.mode=="qlora":
            kw["quantization_config"]=BitsAndBytesConfig(load_in_4bit=True,bnb_4bit_quant_type="nf4",
                                         bnb_4bit_use_double_quant=True,bnb_4bit_compute_dtype=dtype)
        m=AutoModelForCausalLM.from_pretrained(str(a.snapshot),local_files_only=True,trust_remote_code=False,
            use_safetensors=True,torch_dtype=dtype,device_map={"":0},attn_implementation="eager",**kw)
        need(m.config.model_type==profile["model_type"] and bool(getattr(m,"is_loaded_in_4bit",False))==(a.mode=="qlora"),
             "model or quantization mismatch")
        m.requires_grad_(False)
        if a.mode=="qlora":
            m=prepare_model_for_kbit_training(m,use_gradient_checkpointing=False)
        m.config.use_cache=False
        m.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant":False})
        return m.eval()
    def tensors(v):
        return torch.tensor([v],dtype=torch.long,device="cuda:0")
    def evaluate(m):
        """Teacher-forced dev CE, weighted by scored tokens, not semantic judgement or blind evaluation."""
        m.eval()
        losses=[]; total_tokens=0; probe=None; scored=hashlib.sha256()
        with torch.inference_mode():
            for ident,x,y in validation:
                budget()
                output=m(input_ids=tensors(x),labels=tensors(y),use_cache=False)
                loss=float(output.loss)
                need(math.isfinite(loss),"nonfinite dev CE")
                n=sum(v!=-100 for v in y[1:])
                need(n>0,"empty scored dev row")
                losses.append(loss*n); total_tokens+=n
                pos=y.index(next(v for v in y if v!=-100))-1
                if probe is None:
                    probe=output.logits[0,pos].detach().float().cpu().clone()
                scored.update(ident.encode()+b"\0"+struct.pack("!Id",n,loss))
                del output
        return {"mean_response_ce":sum(losses)/total_tokens, "response_tokens":total_tokens,
                "dev_cases":len(validation),"score_sha256":scored.hexdigest()},probe
    m=base()
    base_eval, base_probe=evaluate(m)  # No optimizer exists before this point.
    initial={"runtime":runtime,"recipe_sha256":plan["recipe_sha256"],"scores":base_eval}
    baseline_path=a.out/"baseline.json"
    if a.resume and baseline_path.exists(): need(loadjson(baseline_path)==initial,"resume baseline/runtime drift")
    else: save(baseline_path,initial)
    m=get_peft_model(m,LoraConfig(task_type="CAUSAL_LM",r=8,lora_alpha=16,lora_dropout=0.,
                                  bias="none",target_modules=["q_proj","v_proj"]))
    params={n:p for n,p in m.named_parameters() if p.requires_grad}
    need(len(params)==4*m.config.num_hidden_layers and all(
         any(("."+mod+".lora_"+side+".default.weight") in n for mod in ("q_proj","v_proj") for side in ("A","B"))
         and p.dtype==torch.float32 for n,p in params.items()), "adapter-only FP32 optimizer scope")
    neutral,zero_probe=evaluate(m)
    need(neutral==base_eval and torch.equal(zero_probe,base_probe),"non-neutral initial adapter")
    del zero_probe
    opt=torch.optim.AdamW(list(params.values()),lr=plan["learning_rate"],weight_decay=0.0,foreach=False)
    scaler=torch.amp.GradScaler("cuda",enabled=(dtype==torch.float16))
    progress=a.out/"checkpoint.json"
    def check_opt(step):
        for p in params.values():
            s=opt.state[p]
            need(set(s)=={"step","exp_avg","exp_avg_sq"} and int(s["step"])==step and
                 all(s[k].shape==p.shape and bool(torch.isfinite(s[k]).all()) for k in ("exp_avg","exp_avg_sq")) and
                 bool((s["exp_avg_sq"]>=0).all()),"optimizer state mismatch")
    def checkpoint(step):
        budget(); check_opt(step)
        st=dict(recipe=plan["recipe_sha256"],runtime=runtime,step=step,next=min(step*ACCUM,len(train)),
                adapter={k:v.detach().cpu() for k,v in params.items()},optimizer=opt.state_dict(),scaler=scaler.state_dict(),
                rng=torch.get_rng_state(),cuda_rng=torch.cuda.get_rng_state(0))
        temp=a.out/"next-state.tmp"
        with temp.open("wb") as f:
            torch.save(st,f);f.flush();os.fsync(f.fileno())
        regular(temp,192*1024**2)
        h=filehash(temp); dest=a.out/(h+".pt");temp.replace(dest)
        old=loadjson(progress)["sha256"] if progress.exists() else None
        save(progress,{"sha256":h,"step":step})
        if old is not None and old!=h:
            need(hexstr(old,64),"invalid previous checkpoint reference")
            (a.out/(old+".pt")).unlink(missing_ok=True)
    step=0
    if a.resume and progress.exists():
        ptr=loadjson(progress); h=ptr["sha256"]
        need(hexstr(h,64),"bad checkpoint reference")
        path=a.out/(h+".pt");regular(path,192*1024**2)
        need(filehash(path)==h,"checkpoint corruption")
        st=torch.load(path,map_location="cpu",weights_only=True)
        step=st["step"]
        need(st["recipe"]==plan["recipe_sha256"] and st["runtime"]==runtime and number(step,1,plan["steps"]) and
             step==ptr["step"] and st["next"]==min(step*ACCUM,len(train)) and st["adapter"].keys()==params.keys(),
             "checkpoint identity/position")
        with torch.no_grad():
            for n,p in params.items():
                t=st["adapter"][n]
                need(t.shape==p.shape and t.dtype==p.dtype and bool(torch.isfinite(t).all()),"adapter checkpoint")
                p.copy_(t)
        opt.load_state_dict(st["optimizer"]);check_opt(step)
        scaler.load_state_dict(st["scaler"])
        torch.set_rng_state(st["rng"]); torch.cuda.set_rng_state(st["cuda_rng"],0)
        del st
    while step < plan["steps"]:
        budget();m.train();opt.zero_grad(set_to_none=True)
        batch=train[step*ACCUM:(step+1)*ACCUM]
        n=sum(sum(v!=-100 for v in y[1:]) for _,x,y in batch)
        for _,x,y in batch:
            budget()
            tokens=sum(v!=-100 for v in y[1:])
            loss=m(input_ids=tensors(x),labels=tensors(y),use_cache=False).loss
            need(bool(torch.isfinite(loss)), "nonfinite train loss")
            scaler.scale(loss*(tokens/n)).backward()
            del loss
        scaler.unscale_(opt)
        need(all(p.grad is not None for p in params.values()) and
             all(p.grad is None for p in m.parameters() if not p.requires_grad),"gradient isolation")
        norm=torch.nn.utils.clip_grad_norm_(list(params.values()),1.0,error_if_nonfinite=True)
        need(float(norm)>0,"zero adapter gradient")
        scaler.step(opt);scaler.update();step+=1
        checkpoint(step)
    tuned, adapter_probe=evaluate(m)
    delta=float((adapter_probe-base_probe).abs().max())
    need(math.isfinite(delta) and delta>0,"no measured adapter change")
    with m.disable_adapter():
        disabled,disabled_probe=evaluate(m)
        need(disabled==base_eval and torch.equal(disabled_probe,base_probe),"base changed")
    stage=a.out/"export.tmp"
    stage.mkdir(mode=0o700,exist_ok=True)
    need(not stage.is_symlink() and {p.name for p in stage.iterdir()} <=
         {"adapter_model.safetensors","adapter_config.json","metrics.json","artifact_manifest.json"},
         "unexpected partial export")
    (stage/"artifact_manifest.json").unlink(missing_ok=True)
    weights=get_peft_model_state_dict(m,save_embedding_layers=False)
    need(len(weights)==len(params) and all("lora_" in k for k in weights),"non-adapter export")
    save_file({k:v.detach().cpu().contiguous() for k,v in weights.items()},str(stage/"adapter_model.safetensors"))
    save(stage/"adapter_config.json",peft_config(profile))
    del m,opt,params,weights,scaler
    gc.collect();torch.cuda.empty_cache()
    fresh=base()
    fresh_eval,fresh_probe=evaluate(fresh)
    need(fresh_eval==base_eval and torch.equal(fresh_probe,base_probe),"fresh base mismatch")
    reload_weight_hash=filehash(stage/"adapter_model.safetensors")
    loaded=PeftModel.from_pretrained(fresh,str(stage),is_trainable=False,local_files_only=True)
    reloaded,reload_probe=evaluate(loaded)
    need(tuned==reloaded and torch.equal(adapter_probe,reload_probe),"fresh PEFT reload mismatch")
    verify_snapshot(a.snapshot,profile)
    metrics=dict(scope="paired_development_only",runtime=runtime,
         baseline=base_eval,tuned=tuned,reloaded=reloaded,disabled=disabled,probe_linf=delta,
         optimizer_steps=step,unique_train_used=used,total_train=ntrain,wall_seconds_since_start=
         time.time()-loadjson(a.out/"intent.json")["started_unix"],peak_vram_reserved_bytes=torch.cuda.max_memory_reserved(),
         blind_evaluation=False,quality_improvement_claim=False,provider_billing_measured=False)
    # Producer-side observations, not a user-supplied metrics file or provider billing receipt.
    from contract import digest
    e={"run_id":plan["run_id"],"recipe_sha256":plan["recipe_sha256"],"step":step,"probe_linf":delta,
       "scores":[s["score_sha256"] for s in (base_eval,disabled,tuned,reloaded)],
       "loaded_weights_sha256":reload_weight_hash,"metrics_sha256":digest((canon(metrics)+"\n").encode())}
    save(stage/"metrics.json",metrics)
    budget()
    save(stage/"artifact_manifest.json",artifact(plan,stage,evidence=e))
    stage.rename(a.out/"export")
