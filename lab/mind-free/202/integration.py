"""Bind reviewed code/data to the notebook. Only this layer writes staged inputs."""
import base64
import random
import types
import zipfile
import zlib

def verified_bytes(name):
    spec=PROVENANCE["embedded"][name]
    decoder=zlib.decompressobj()
    # The output cap also bounds malformed compressed data.
    raw=decoder.decompress(base64.b64decode(PAYLOAD[name],validate=True),spec["bytes"]+1)
    if len(raw)!=spec["bytes"] or not decoder.eof or decoder.unused_data or sha(raw)!=spec["sha256"]:
        raise ValueError("embedded_input_digest_"+name)
    return raw

def load_component(name):
    raw=verified_bytes(name+".py")
    # Immutable source comes from the exact notebook, not import search paths.
    module=types.ModuleType("_mind202_"+name)
    module.__file__=name+".py"
    sys.modules[module.__name__]=module
    try: exec(compile(raw,module.__file__,"exec"),module.__dict__)
    except BaseException:
        del sys.modules[module.__name__]
        raise
    return module

def data_rows(name):
    return [json.loads(x) for x in verified_bytes(name).decode("utf-8").splitlines()]

def train_data(root,trainer):
    # Staging intentionally does not include quick or test, much less fixture rows.
    with tempfile.TemporaryDirectory(prefix="inputs-",dir=root) as tmp:
        expected={}
        for n in trainer.FILES:
            b=verified_bytes(n)
            (Path(tmp)/n).write_bytes(b)
            expected[n]=PROVENANCE["embedded"][n]["sha256"]
        return trainer.dataset_from(tmp,PROVENANCE["components"]["203"],expected)

def model_path(spec):
    return Path(os.environ.get("MIND_MODEL_DIR","/kaggle/input/ai-world-mind-weights"))/spec["revision"]

def offline_pins(pins,env):
    for key in ("HF_HUB_OFFLINE","TRANSFORMERS_OFFLINE","HF_HUB_DISABLE_TELEMETRY","HF_HUB_DISABLE_IMPLICIT_TOKEN","DO_NOT_TRACK"):
        os.environ[key]="1"
    for k,v in pins.items():
        if (env["packages"].get(k) or "").split("+")[0]!=v: raise Blocked("package_version_"+k)

def train_sample(data,config):
    # Check the verified #204 cohort before accepting reports/partial attempt files.
    rng=random.Random(config.seed)
    order=list(range(len(data["train"])));rng.shuffle(order)
    groups={}
    for row in data["validation"]: groups.setdefault(row["language"],[]).append(row)
    for group in groups.values(): rng.shuffle(group)
    cases=[]
    while len(cases)<min(config.eval_count,len(data["validation"])):
        for lang in sorted(groups):
            if groups[lang] and len(cases)<config.eval_count: cases.append(groups[lang].pop())
    return cases

def validated_adapter(path,spec,expected,config):
    if path.is_symlink() or not path.is_file() or not 0<path.stat().st_size<=32*1024**2:
        raise ValueError("adapter_archive_size")
    raw=path.read_bytes()
    names={"adapter_config.json","adapter_model.safetensors","manifest.json"}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if len(z.infolist())!=3 or set(z.namelist())!=names or sum(i.file_size for i in z.infolist())>32*1024**2:
            raise ValueError("adapter_archive_members")
        m=json.loads(z.read("manifest.json"))
        if (m["model_revision"]!=spec["revision"] or m["tokenizer_revision"]!=spec["revision"]
            or m["data_revision"]!=PROVENANCE["components"]["203"] or m["hashes"]!=expected
            or m["config"]!=config or m["trainable_adapter_only"] is not True or m["base_model"]!=spec["repo"]
            or set(m["files"])!=names-{"manifest.json"}
            or any(sha(z.read(n))!=h for n,h in m["files"].items())):
            raise ValueError("adapter_archive_identity")
    return raw

def attempts_in(path,plan):
    if not path.exists(): return []
    if path.is_symlink() or path.stat().st_size>1024*1024: raise ValueError("trainer_journal_size")
    keys=set(row(plan[0][0],plan[0][1],plan[0][2],"ok"))
    raw=path.read_bytes()
    # Recover only complete newline-terminated records. A killed process may leave a trailing fragment.
    parts=raw.split(b"\n")[:-1]
    rows=[{k:v for k,v in json.loads(s).items() if k in keys} for s in parts]
    validate_resume(rows,plan)
    return rows

def train_job(base,run_id,spec,provenance,env):
    trainer=load_component("train204")
    pack=load_component("pack203")
    config=trainer.Config(seq=1024)  # fixed; reject overflow, no clipping visible context
    offline_pins(trainer.PINS,env)
    import torch
    env.update(cuda_build=torch.version.cuda,cuda_checked=True)
    if not torch.cuda.is_available(): raise Blocked("no_gpu")
    free,total=torch.cuda.mem_get_info(0)
    env.update(device_zero_free_bytes=free,device_zero_total_bytes=total)
    if free<10*2**30: raise Blocked("insufficient_device_zero_memory")
    work=base/".mind-train"
    if work.is_symlink(): raise ValueError("symlink_at_train_state")
    work.mkdir(exist_ok=True,mode=0o700)
    data=train_data(work,trainer)
    from dataclasses import asdict
    cfg=asdict(config)
    cases=train_sample(data,config)
    plan=[(c,m,"rules:"+data["data_revision"] if m=="rules" else spec["revision"])
          for m in ("rules","base","adapter") for c in cases]
    identity=enc({"stamp":sha(enc([provenance,run_id,"train",spec["revision"],cfg]))})
    identity_file=work/"identity.json"
    job=work/"job"
    if any(p.is_symlink() for p in (identity_file,job)): raise ValueError("symlink_at_train_checkpoint")
    if identity_file.exists() and identity_file.read_bytes()!=identity: raise ValueError("trainer_wrong_run")
    if not identity_file.exists():
        if job.exists(): raise ValueError("trainer_foreign_state")
        atomic(identity_file,identity)
    if job.exists() and any(p.is_symlink() for p in job.iterdir()): raise ValueError("symlink_at_train_step")
    archive=job/"adapter.zip"
    ck=job/"checkpoint.pt"
    resume_log=job/"attempts-resume.jsonl"
    use_log=resume_log if resume_log.exists() else job/"attempts.jsonl"
    failure=None
    if not archive.exists():
        try:
            # #204 appends to this log on resume; DO NOT count previous attempt rows twice.
            if ck.exists():
                use_log=resume_log
                use_log.unlink(missing_ok=True)
            factory=trainer.make_4b_factory(model_path(spec),spec,verify_weights)
            trainer.run(factory,data,job,config,pack.rules,pack.score,resume=ck.exists())
        except (Blocked, OSError, ValueError, RuntimeError, MemoryError) as err:
            failure="trainer_"+type(err).__name__
    rows=attempts_in(use_log,plan)
    metrics=metrics_for(pack,cases,rows,("rules","base","adapter"))
    if failure or not archive.exists():
        return rows,"blocked",failure or "trainer_no_verified_archive",len(plan),metrics,None
    result=json.loads((job/"training-report.json").read_bytes())
    if (result["state"]!="complete" or result["profile"]!="4b_lora" or result["reload_exact"] is not True
        or result["completed_steps"]!=config.steps or result["recommendation"]!="do_not_deploy"
        or len(rows)!=len(plan)):
        raise ValueError("trainer_unproven_completion")
    keys=set(rows[0])
    if [{k:v for k,v in r.items() if k in keys} for r in result["rows"]]!=rows:
        raise ValueError("trainer_report_journal_mismatch")
    blob=validated_adapter(archive,spec,data["hashes"],cfg)
    metrics["training"]={k:result[k] for k in ("profile","completed_steps","reload_exact","average_score","new_flags","recommendation")}
    clean=all(r["status"]=="ok" for r in rows)
    return rows,"train_complete" if clean else "incomplete",None,len(plan),metrics,blob if clean else None

def metrics_for(pack,cases,rows,methods):
    return {m:pack.evaluate(cases,[r for r in rows if r["method"]==m]) for m in methods}
