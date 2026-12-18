"""Immutable local inputs shared by the planner and offline GPU worker (stdlib only)."""
import hashlib
import json
import math
import os
import re
import shutil
import time
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
GIB = 1024**3
SYSTEM = ("Return only JSON with intent, first_step, rationale (one short factual reason), "
          "and abstain (boolean), in the observation's language. Do not claim an action was executed.")
SRC = ("contract.py", "prepare.py", "worker.py", "code_proof.py", "profiles.json", "requirements.txt")
CAP_SECONDS = 21600
CAP_STEPS = 4096
CAP_OUTPUT = 1024**3
CAP_SEQ = 1024
CAP_ROWS = 100000
ACCUM = 8
SEED = 1701


def need(ok, message):
    if not ok:
        raise ValueError(message)


def strict(data):
    def pairs(ps):
        d = {}
        for k, v in ps:
            need(k not in d, "duplicate JSON key")
            d[k] = v
        return d
    def bad(_):
        raise ValueError("nonfinite JSON")
    return json.loads(data, object_pairs_hook=pairs, parse_constant=bad)


def canon(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def regular(path, max_bytes):
    need(not path.is_symlink() and path.is_file() and 0 < path.stat().st_size <= max_bytes,
         "missing, linked, empty, or oversized: " + path.name)


def filehash(path, algorithm="sha256"):
    n = path.stat().st_size
    h = hashlib.sha256() if algorithm == "sha256" else hashlib.sha1(b"blob "+str(n).encode()+b"\0")
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()


def loadjson(path, max_bytes=128*1024):
    regular(path, max_bytes)
    return strict(path.read_bytes().decode("utf-8"))


def save(path, obj):
    tmp = path.with_suffix(path.suffix + ".tmp")
    need(not tmp.is_symlink() and not path.is_symlink(), "linked output")
    with tmp.open("w", encoding="utf-8") as fp:
        fp.write(canon(obj) + "\n")
        fp.flush()
        os.fsync(fp.fileno())
    tmp.replace(path)


def hexstr(v, n):
    return isinstance(v, str) and re.fullmatch("[0-9a-f]{"+str(n)+"}", v) is not None


def number(v, low, high):
    return type(v) is int and low <= v <= high


def normalized(x):
    return " ".join(unicodedata.normalize("NFKC", x).casefold().split())


def verify_data(root):
    need(not root.is_symlink() and root.is_dir(), "data root")
    manifest = loadjson(root/"manifest.json", 4*1024**2)
    data, by, hashes = {}, {}, {}
    need(manifest.get("schema_version")=="gpu-resident-sft/v1" and manifest.get("closed_test_included") is False and
         manifest.get("train_is_open") is True and manifest.get("validation_is_open") is True and
         set(manifest.get("files",{}))=={"train.jsonl","validation.jsonl"}, "unexpected closed data or split manifest")
    groups = ("case_id", "family_id", "scene_or_world_id", "translation_group", "source_id", "causal_template", "observation")
    for split in ("train", "validation"):
        name = split + ".jsonl"
        p = root/name
        regular(p, 128*1024**2)
        pin = manifest["files"][name]["sha256"]
        hashes[name[:-6]+"_sha256"] = pin
        seen = {k: set() for k in groups}
        rows = []
        h = hashlib.sha256()
        with p.open("rb") as fh:
            for raw in fh:
                need(len(raw) <= 32768 and raw.endswith(b"\n") and not b"\r" in raw, "invalid JSONL framing")
                h.update(raw)
                r = strict(raw.decode("utf-8"))
                need(r["schema_version"] == "gpu-resident-sft/v1" and r["split"] == split and
                     r["language"] in ("ru", "uk"), "wrong schema or split")
                target, provenance = r["target"], r["provenance"]
                need(set(target)=={"intent","first_step","rationale","abstain"} and
                     type(target["abstain"]) is bool and all(type(target[k]) is str and 0 < len(target[k].strip()) <= 2000
                        for k in ("intent","first_step","rationale")), "invalid target")
                need(provenance["kind"] == "authored_synthetic" and
                     all(type(provenance[k]) is str and provenance[k].strip()
                         for k in ("source_id","causal_template","translation_group")), "provenance")
                vals = {k: r[k] for k in ("case_id","family_id","scene_or_world_id","observation")}
                vals.update({k:provenance[k] for k in ("translation_group","source_id","causal_template")})
                for k, v in vals.items():
                    need(type(v) is str and v.strip() and len(v) <= (12000 if k=="observation" else 256), "invalid "+k)
                    v = normalized(v)
                    if k in ("case_id","observation"):
                        need(v not in seen[k], "duplicate "+k)
                    seen[k].add(v)
                rows.append(r)
                need(len(rows)<=CAP_ROWS, "row cap")
        need(rows and hexstr(pin,64) and h.hexdigest()==pin and
             number(manifest["files"][name]["rows"],len(rows),len(rows)), "corpus hash/count")
        data[split], by[split] = rows, seen
    for k in groups:
        need(by["train"][k].isdisjoint(by["validation"][k]), "cross-split leakage: "+k)
    return data, hashes


def verify_snapshot(path, profile):
    need(path.is_dir() and not path.is_symlink() and
         {p.name for p in path.iterdir()} == set(profile["files"]), "snapshot allowlist")
    for name, meta in profile["files"].items():
        p = path/name
        regular(p, meta["size"])
        need(p.stat().st_size == meta["size"] and filehash(p, meta["algorithm"]) == meta["digest"], "snapshot digest: "+name)


def encode(tok, row):
    obs, ans = row["observation"], canon(row["target"])
    need(not any(t in obs or t in ans for t in tok.all_special_tokens if t), "embedded role/control token")
    prompt = tok.apply_chat_template([{"role":"system","content":SYSTEM},{"role":"user","content":obs}],
                                     tokenize=True, add_generation_prompt=True)
    body = tok.encode(ans, add_special_tokens=False)
    need(prompt and body and type(tok.eos_token_id) is int and tok.eos_token_id not in body, "empty or invalid answer")
    tail = body+[tok.eos_token_id]
    need(len(prompt)+len(tail)<=CAP_SEQ, "context exceeded; no truncation")
    return prompt+tail, [-100]*len(prompt)+tail


def recipe(size, mode, steps, wall, val_n, code_sha, data, hashes):
    profiles = loadjson(HERE/"profiles.json")
    need(size in profiles and mode in ("lora","qlora") and
         number(steps,1,min(CAP_STEPS, math.ceil(len(data["train"])/ACCUM))) and
         number(wall,1,CAP_SECONDS) and number(val_n,1,min(2048,len(data["validation"]))) and hexstr(code_sha,40),
         "invalid profile, step/window/validation bound, or commit")
    profile = profiles[size]
    conf = dict(size=size, adapter_type=mode, steps=steps, seconds=wall, validation_n=val_n,
                train_count=len(data["train"]), validation_count=len(data["validation"]), code_sha=code_sha,
                base_model={k:profile[k] for k in ("repo_id","revision")}, data=hashes,
                source_sha256={f:filehash(HERE/f) for f in SRC}, accum=ACCUM, max_length=CAP_SEQ,
                seed=SEED, rank=8, alpha=16, learning_rate=0.0001)
    sha = digest(canon(conf).encode())
    return {**conf,"recipe_sha256":sha,"run_id":"lora-"+sha[:24]}


def permit(plan, p, now=None, intent=None):
    now=time.time() if now is None else now
    # Absolute wall clock comes from a separately trusted operator permit, not writable job state.
    start=p.get("not_before_unix")
    need(number(start,1,int(now)) and now < start+plan["seconds"],"outside original approval window")
    deadline=start+plan["seconds"]
    original_start=start
    if intent is not None:
        need(set(intent)=={"recipe_sha256","started_unix","deadline_unix","permit_sha256"} and
             intent["recipe_sha256"]==plan["recipe_sha256"] and
             intent["permit_sha256"]==digest(canon(p).encode()) and
             number(intent["started_unix"],start,start) and number(intent["deadline_unix"],deadline,deadline),
             "expired or altered original intent/permit")
    need(set(p)=={"run_id","recipe_sha256","not_before_unix","expires_unix","account_limit_ref","auditor_ref",
                  "confirmed_max_usd","max_seconds","confirmed_capacity_seconds","no_overage","approved_training"} and
         p["run_id"]==plan["run_id"] and p["recipe_sha256"]==plan["recipe_sha256"] and
         type(p["confirmed_max_usd"]) in (int,float) and p["confirmed_max_usd"]==0 and
         p["no_overage"] is True and p["approved_training"] is True and
         number(p["max_seconds"],plan["seconds"],plan["seconds"]) and
         number(p["confirmed_capacity_seconds"],plan["seconds"],7*86400) and
         number(p["expires_unix"],deadline,original_start+7*86400) and
         all(isinstance(p[k],str) and bool(p[k].strip()) for k in ("account_limit_ref","auditor_ref")),
         "no valid run-specific approval / verified zero-cost capacity")
    # Evidence references alone do not query a provider or prove a credit balance.
    return dict(recipe_sha256=plan["recipe_sha256"],started_unix=original_start,deadline_unix=deadline,
                permit_sha256=digest(canon(p).encode()))


def peft_config(profile):
    return dict(peft_type="LORA", task_type="CAUSAL_LM", inference_mode=True,
                base_model_name_or_path=profile["repo_id"], revision=profile["revision"],
                r=8, lora_alpha=16, lora_dropout=0.0, bias="none", target_modules=["q_proj","v_proj"])


def recover_export_stage(stage):
    """Interrupted atomic JSON writes are private scratch, never evidence or model inputs."""
    stage.mkdir(mode=0o700,exist_ok=True)
    stable={"adapter_model.safetensors","adapter_config.json","metrics.json","artifact_manifest.json"}
    temporary={n+".tmp" for n in stable if n.endswith(".json")}
    need(not stage.is_symlink() and all(not p.is_symlink() and p.is_file() and p.name in stable|temporary
         for p in stage.iterdir()), "unexpected partial export")
    for n in temporary|{"artifact_manifest.json"}:
        (stage/n).unlink(missing_ok=True)


def artifact(plan, root, *, synthetic=False, evidence=None):
    names = {"adapter_model.safetensors","adapter_config.json","metrics.json"}
    need(root.is_dir() and set(p.name for p in root.iterdir()) == names, "export allowlist")
    metrics=loadjson(root/"metrics.json")
    if synthetic:
        need(evidence is None and metrics=={"synthetic_transport_fixture":True,"training_was_not_run":True}, "fixture metrics required")
        measurements={"status":"synthetic_fixture","cost_status":"not_measured"}
    else:
        need("training_was_not_run" not in metrics and "synthetic_transport_fixture" not in metrics and
             metrics.get("scope")=="paired_development_only" and number(metrics.get("optimizer_steps"),plan["steps"],plan["steps"]) and
             metrics.get("tuned")==metrics.get("reloaded") and metrics.get("baseline")==metrics.get("disabled") and
             all(isinstance(metrics.get(k),dict) and hexstr(metrics[k].get("score_sha256"),64) and
                 number(metrics[k].get("dev_cases"),plan["validation_n"],plan["validation_n"]) and
                 number(metrics[k].get("response_tokens"),plan["validation_n"],plan["validation_n"]*CAP_SEQ) and
                 type(metrics[k].get("mean_response_ce")) in (int,float) and math.isfinite(metrics[k]["mean_response_ce"]) and
                 metrics[k]["mean_response_ce"]>=0 for k in ("baseline","disabled","tuned","reloaded")) and
             len({metrics[k]["response_tokens"] for k in ("baseline","disabled","tuned","reloaded")})==1 and
             type(metrics.get("probe_linf")) in (int,float) and math.isfinite(metrics["probe_linf"]) and metrics["probe_linf"]>0 and
             metrics.get("provider_billing_measured") is False, "not verified training metrics")
        need(isinstance(evidence,dict) and set(evidence)=={"run_id","recipe_sha256","step","scores","probe_linf","loaded_weights_sha256","metrics_sha256"} and
             evidence["run_id"]==plan["run_id"] and evidence["recipe_sha256"]==plan["recipe_sha256"] and
             evidence["step"]==metrics["optimizer_steps"] and evidence["probe_linf"]==metrics["probe_linf"] and
             evidence["scores"]==[metrics[k]["score_sha256"] for k in ("baseline","disabled","tuned","reloaded")] and
             evidence["loaded_weights_sha256"]==filehash(root/"adapter_model.safetensors") and
             evidence["metrics_sha256"]==filehash(root/"metrics.json"),"missing or inconsistent live worker evidence")
        measurements={"status":"verified_local_run","cost_status":"provider_unverified"}
    files=[]
    for name in sorted(names):
        p=root/name
        regular(p, 128*1024**2)
        files.append({"name":name,"size_bytes":p.stat().st_size,"sha256":filehash(p)})
    return dict(schema_version=1, run_id=plan["run_id"], base_model=plan["base_model"], data=plan["data"],
                code_sha=plan["code_sha"], recipe_sha256=plan["recipe_sha256"], adapter_type=plan["adapter_type"],
                measurements=measurements, files=files)
