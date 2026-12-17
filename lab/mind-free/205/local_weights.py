"""Offline 4B host for a pre-staged, immutable #202 snapshot. No downloads."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
SPEC = json.loads((HERE/"baseline.json").read_text())
REV = "cdbee75f17c01a7cc42f958dc650907174af0554"
FIX_REV = "synthetic-random-qwen3-v1"

def require(test, label):
    if not test: raise ValueError(label)

def sha(raw): return hashlib.sha256(raw).hexdigest()

def check_snapshot(folder):
    require(sha(json.dumps(SPEC,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode())=="9755b95d508dc152e95abe326f2b8e2aa9cea46b4a3cea2f8f9e5e6405b221a0", "base manifest differs from #202")
    folder = Path(folder)
    # Exact allow-list prevents tokenizer/config overrides from an unreviewed snapshot.
    require({p.name for p in folder.iterdir()} == set(SPEC["files"]), "snapshot file set")
    for name, meta in SPEC["files"].items():
        p = folder/name
        require(p.is_file() and not p.is_symlink() and p.stat().st_size == meta["size"], "snapshot size/type")
        d = meta["digest"]
        h = hashlib.sha256() if len(d)==64 else hashlib.sha1(f"blob {meta['size']}\0".encode())
        with p.open("rb") as f:
            for part in iter(lambda:f.read(1024*1024),b""): h.update(part)
        require(h.hexdigest()==d, "snapshot digest")

def attach(model, archive, expected_sha, *, fixture=False):
    """Only unpack a reviewed #204 release; never load optimizer/checkpoint pickle."""
    from peft import PeftModel
    require(Path(archive).stat().st_size <= 256<<20, "adapter size")
    raw=Path(archive).read_bytes()
    require(sha(raw)==expected_sha, "adapter hash (must come from independent review)")
    import io
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=["adapter_config.json","adapter_model.safetensors","manifest.json"]
        require(sorted(z.namelist())==sorted(names), "adapter file set")
        for name,limit in zip(names,[1<<20,256<<20,1<<20]):
            require(z.getinfo(name).file_size<=limit,"member size")
        m=json.loads(z.read("manifest.json"))
        rev=FIX_REV if fixture else REV
        base="local-fixture" if fixture else SPEC["repo"]
        require(m["config"]["fixture"] is fixture and m["model_revision"]==rev and
                m["tokenizer_revision"]==rev and m["base_model"]==base,"adapter revision")
        with tempfile.TemporaryDirectory() as td:
            for n in names[:2]:
                b=z.read(n)
                require(sha(b)==m["files"][n],"adapter member digest")
                (Path(td)/n).write_bytes(b)
            conf=json.loads((Path(td)/names[0]).read_bytes())
            require(conf["revision"]==rev and conf["base_model_name_or_path"]==base and
                    conf["peft_type"]=="LORA","peft revision")
            return PeftModel.from_pretrained(model,td,is_trainable=False,local_files_only=True).eval()

def offline():
    for key in ("HF_HUB_OFFLINE","TRANSFORMERS_OFFLINE","HF_HUB_DISABLE_TELEMETRY","DO_NOT_TRACK"):
        os.environ[key]="1"

def load(folder, archive=None, expected_sha=None):
    offline()
    check_snapshot(folder)
    import torch
    from transformers import AutoTokenizer,AutoModelForCausalLM
    kw={"local_files_only":True,"trust_remote_code":False}
    device="cuda:0" if torch.cuda.is_available() else "cpu"
    dtype=torch.bfloat16 if device=="cpu" or torch.cuda.is_bf16_supported() else torch.float16
    tok=AutoTokenizer.from_pretrained(folder,**kw)
    model=AutoModelForCausalLM.from_pretrained(folder,torch_dtype=dtype,use_safetensors=True,**kw).to(device).eval()
    if archive: model=attach(model,archive,expected_sha)
    return generator(model,tok)

def generator(model,tok):
    import torch
    def complete(messages, limit):
        ids=tok.apply_chat_template(messages,tokenize=True,add_generation_prompt=True,enable_thinking=False)
        require(0<len(ids)<=4096, "context length")
        ids=torch.tensor([ids],device=next(model.parameters()).device)
        with torch.inference_mode():
            out=model.generate(input_ids=ids,attention_mask=torch.ones_like(ids),do_sample=False,
                    max_new_tokens=min(limit,192),pad_token_id=tok.eos_token_id)
        suffix=out[0,ids.shape[1]:]
        content=tok.decode(suffix,skip_special_tokens=True)
        # Never rewrite truncated JSON or pilot-only answers into successful game actions.
        require(len(suffix)>0 and int(suffix[-1])==tok.eos_token_id,"unfinished generation")
        valid_reflection(content)
        return content
    return complete

def valid_reflection(s):
    d=json.loads(s)
    require(isinstance(d,dict) and isinstance(d.get("thought"),str) and
            isinstance(d.get("intents"),list) and (d["thought"].strip() or d["intents"]), "not a game reflection")
    for item in d["intents"]:
        wish=item if isinstance(item,str) else (item.get("wish",item.get("intent")) if isinstance(item,dict) else None)
        require(isinstance(wish,str) and any(c.isalpha() for c in wish), "invalid game intent")
