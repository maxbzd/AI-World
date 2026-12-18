"""Synthetic, stdlib-only LoRA acceptance; no torch, model, cloud, credentials or weights.
Usage: python3 -B lora_checks.py /path/to/pinned/lora EXACT_SHA
"""
import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

PINS={"0.5B":("Qwen/Qwen2.5-0.5B-Instruct","7ae557604adf67be50417f59c2c2f167def9a775",999597690,988097824),
      "1.5B":("Qwen/Qwen2.5-1.5B-Instruct","989aa7980e4cf806f80c7fef2b1adb7bc71aa306",3098967011,3087467144),
      "4B":("Qwen/Qwen3-4B-Instruct-2507","cdbee75f17c01a7cc42f958dc650907174af0554",8060907830,8044982000)}
def sha(b):return hashlib.sha256(b).hexdigest()
def write(root,rows):
    man={"schema_version":"gpu-resident-sft/v1","train_is_open":True,"validation_is_open":True,"closed_test_included":False,"files":{}}
    for s,rr in rows.items():
        name=s+".jsonl"
        data=b"".join((json.dumps(r,ensure_ascii=False)+"\n").encode() for r in rr)
        (root/name).write_bytes(data);man["files"][name]={"sha256":sha(data),"rows":len(rr)}
    (root/"manifest.json").write_text(json.dumps(man))
def row(split,i):
    k=f"{split}-{i}"
    return {"schema_version":"gpu-resident-sft/v1","split":split,"case_id":"case-"+k,"family_id":"family-"+split,
            "scene_or_world_id":"world-"+split,"language":("uk","ru")[i%2],
            "observation":("Уточню час ","Сверю расписание ")[i%2]+k,"target":{"intent":"I","first_step":"S","rationale":"R","abstain":True},
            "provenance":{"kind":"authored_synthetic","source_id":"author-"+split,"causal_template":"causal-"+split,"translation_group":"translation-"+k}}
def rejected(fn):
    try:fn()
    except (ValueError,KeyError,TypeError,OSError):return True
    return False

class TokenFixture:
    eos_token_id=71
    all_special_tokens=["<|audit_eos|>"]
    def apply_chat_template(self,messages,tokenize,add_generation_prompt):
        assert tokenize and add_generation_prompt
        assert [m["role"] for m in messages]==["system","user"]
        self.seen=messages[1]["content"]
        return [19,22,33,54]
    def encode(self,ans,add_special_tokens):
        assert not add_special_tokens
        self.target=json.loads(ans)
        return [11,12,17]

def checks(src,source_sha):
    sys.path.insert(0,str(src))
    import contract as c
    profiles=json.loads((src/"profiles.json").read_bytes());assert set(profiles)==set(PINS)
    for size,(name,rev,total,weight) in PINS.items():
        p=profiles[size];assert (p["repo_id"],p["revision"])==(name,rev)
        assert sum(f["size"] for f in p["files"].values())==total
        assert sum(f["size"] for n,f in p["files"].items() if n.endswith(".safetensors"))==weight
        assert all(len(f["digest"])==64 and f["algorithm"]=="sha256" for n,f in p["files"].items() if n.endswith(".safetensors"))
    split={s:[row(s,n) for n in range(9)] for s in ("train","validation")}
    with tempfile.TemporaryDirectory(prefix="audit-eval-toy-") as tmp:
        root=Path(tmp);data=root/"data";data.mkdir();write(data,split)
        def cli(command,mode="lora",size="0.5B",extra=()):
            return subprocess.run([sys.executable,"-B",str(src/"prepare.py"),command,"--data",str(data),
                     "--size",size,"--mode",mode,"--code-sha",source_sha,"--steps","2","--validation-n","2","--seconds","1800",*extra],
                     text=True,capture_output=True,timeout=10)
        ids=set()
        for size in PINS:
            for mode in ("lora","qlora"):
                res=cli("plan",mode,size);assert res.returncode==0,res.stderr
                p=json.loads(res.stdout); plan=p["plan"]
                assert plan["base_model"]["revision"]==PINS[size][1] and plan["steps"]==2
                assert plan["data"]=={s+"_sha256":sha((data/(s+".jsonl")).read_bytes()) for s in split}
                assert p["resource_estimates"]["currently_authorized_gpu_hours"]==0 and p["resource_estimates"]["gpu_hours_ceiling_if_approved"]==.5
                ids.add(plan["run_id"])
        assert len(ids)==6
        res=cli("train",extra=("--out",str(root/"must-not-create"),"--snapshot",str(root/"no-weights")))
        assert res.returncode==2 and not (root/"must-not-create").exists() and "permit" in res.stderr.lower()
        fields=["case_id","observation","family_id","scene_or_world_id","translation_group","causal_template","source_id"]
        for k in fields:
            mod=copy.deepcopy(split)
            left=mod["train"][0];right=mod["validation"][0]
            if k not in left:left,right=left["provenance"],right["provenance"]
            right[k]="  "+left[k].upper()+" ";write(data,mod)
            assert rejected(lambda:c.verify_data(data)),k
        write(data,split)
        tok=TokenFixture(); r=split["train"][0];x,y=c.encode(tok,r)
        assert tok.seen==r["observation"] and tok.target==r["target"]
        assert x==[19,22,33,54,11,12,17,71] and y==[-100]*4+[11,12,17,71]
        for bad in [dict(r,observation=r["observation"]+"<|audit_eos|>"),dict(r,target=dict(r["target"],rationale="<|audit_eos|>"))]:
            assert rejected(lambda:c.encode(tok,bad))
        no_run=root/"not-trained";no_run.mkdir()
        for n,bytes_ in [("adapter_config.json",b"{}"),("metrics.json",b'{"synthetic_transport_fixture":true,"training_was_not_run":true}'),
                         ("adapter_model.safetensors",b"example, not trained weights")]:
            (no_run/n).write_bytes(bytes_)
        assert rejected(lambda:c.artifact(plan,no_run)),"synthetic fixture promoted to verified_local_run"
        assert "torch" not in sys.modules
    return {"size_mode_plans":6,"source_profiles":3,"normalized_cross_split_negative_controls":7,"forbidden_text_tokens":2,
            "prompt_masked_tokens":4,"target_plus_eos_scored_tokens":4,"synthetic_promotion_rejected":True,
            "models_run":0,"gpu_hours":0,"cost_usd":0}
if __name__=="__main__":
    print(json.dumps(checks(Path(sys.argv[1]).resolve(),sys.argv[2]),sort_keys=True))
