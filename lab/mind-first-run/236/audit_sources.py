"""Reviewer utility only. Never package this file. Anonymous fixed official resource checks."""
import argparse
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen
import run236 as r

D=Path(__file__).resolve().parent
M=json.loads((D/"manifest.json").read_bytes())
HF="https://huggingface.co/"
FILE=HF+r.MODEL+"/resolve/"+r.REV+"/"


def check_repo(repo):
    def get(entry,path=None):
        return subprocess.check_output(["git","-C",str(repo),"show",entry["sha"]+":"+(path or entry["path"])])
    p=M["provenance"]
    pilot=json.loads(get(p["pilot202"]))["baseline"]
    reg=json.loads(get(p["registry208"]))["profiles"][0]
    assert pilot["repo"]==reg["repo"]==r.MODEL and pilot["revision"]==reg["revision"]==r.REV
    assert set(pilot["files"])==set(r.FILES)
    by_name={x["path"]:x for x in reg["files"]}
    for k,(size,digest) in r.FILES.items():
        src=by_name[k]
        assert pilot["files"][k]=={"size":src["size"],"digest":src["digest"]}
        assert (size,digest)==(src["size"],src.get("observed_sha256",src["digest"]))
    assert get(p["inputs209"])==r.PUBLIC.encode()
    tr=[json.loads(l) for l in get(p["inputs209"],"lab/mind-benchmark/209/evidence/tokenization.jsonl").splitlines()]
    locks={x["case_id"]:[x["prompt_sha256"],x["token_ids_sha256"]] for x in tr if x["method_id"]==r.MODEL+"@free"}
    assert locks==r.PROMPT_LOCKS
    for k,v in p["contract211"]["sha256"].items():
        assert r.sha(get(p["contract211"],p["contract211"]["path"]+"/"+k))==v
    return {"model_files":len(r.FILES),"cases":len(r.rows()),"prompt_locks":len(locks),"schema_files":2}


def check_hub():
    # Never open safetensors bodies, request auth, print redirect URLs or retain signed headers.
    with urlopen(HF+"api/models/"+r.MODEL+"/revision/"+r.REV+"?blobs=true",timeout=25) as res:
        meta=json.loads(res.read(200000))
    assert meta["sha"]==r.REV and meta["private"] is False and meta["gated"] is False
    by_name={x["rfilename"]:x for x in meta["siblings"]}
    heads={}
    for name,(size,digest) in r.FILES.items():
        f=by_name[name]
        assert f["size"]==size
        if name.endswith(".safetensors"):
            assert f["lfs"]["sha256"]==digest
            with urlopen(Request(FILE+name,method="HEAD"),timeout=25) as reply:
                assert reply.status==200 and int(reply.headers["Content-Length"])==size
                heads[name]=reply.status
    return {"repo":r.MODEL,"revision":r.REV,"gated":False,"private":False,"model_weights_downloaded":0,"heads":heads}


def check_tokenization():
    # Two public byte-verified tokenizer files, NOT a model download and NOT a model generation.
    from tokenizers import Tokenizer
    from jinja2.sandbox import ImmutableSandboxedEnvironment
    from importlib.metadata import version
    assert version("tokenizers")==r.PKG["tokenizers"] and version("jinja2")==r.PKG["jinja2"]
    with tempfile.TemporaryDirectory() as td:
        td=Path(td)
        for k in ("tokenizer.json","tokenizer_config.json"):
            n,digest=r.FILES[k]
            with urlopen(FILE+k,timeout=45) as res:
                data=res.read(n+1)
            assert len(data)==n and r.sha(data)==digest
            (td/k).write_bytes(data)
        tok=Tokenizer.from_file(str(td/"tokenizer.json"))
        t=json.loads((td/"tokenizer_config.json").read_bytes())["chat_template"]
        templ=ImmutableSandboxedEnvironment(trim_blocks=True,lstrip_blocks=True).from_string(t)
        for x in r.rows():
            visible=r.canon({k:x[k] for k in ("observation","allowed_tools")})
            prompt=templ.render(messages=[dict(role="system",content=r.SYSTEM),dict(role="user",content=visible)],
                                tools=None,add_generation_prompt=True,enable_thinking=False)
            r.prompt_check(x["case_id"],prompt,tok.encode(prompt,add_special_tokens=False).ids)
    return {"prompt_and_token_hashes_matched":12,"model_generations":0}


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions must be enabled.")
    p=argparse.ArgumentParser(__doc__)
    p.add_argument("--repo",type=Path)
    p.add_argument("--public-heads",action="store_true")
    p.add_argument("--public-tokenizer",action="store_true")
    a=p.parse_args()
    if a.repo: print(r.canon(check_repo(a.repo)))
    if a.public_heads: print(r.canon(check_hub()))
    if a.public_tokenizer: print(r.canon(check_tokenization()))
