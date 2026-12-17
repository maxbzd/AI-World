"""Offline deterministic build from exact reviewed Git objects; never import component code."""
import argparse
import base64
import hashlib
import json
import os
import subprocess
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
H = lambda b: hashlib.sha256(b).hexdigest()
R203 = "522d9169de703aadf66ebd86b2e2e42409e6036b"
R204 = "30d1d95ea8cacd3e07ecbe86d30795d5837b4e5f"
DATA = {
    "quick.jsonl": (16, "529aa71671e4457a8480ffb018d19d8aee7a4800f183d368342db0923db08a13"),
    "train.jsonl": (960, "75651370f2a28c902a1083cae6ac463e521e8b4fbe58516f4a91a113f0aa24e8"),
    "train_targets.jsonl": (960, "a98903674ac00b8ddd65dabaf9cb1efc10a6762b0f4287e3d50cc3df0de532be"),
    "validation.jsonl": (160, "0e564b531ece03dfccdda34827cc7beaf03d817d30a81aef638a81c7816df00e"),
    "test.jsonl": (256, "53eb4dab97c07312cc31c3395237546885987637394cb47c048e193b212b940e"),
}
CODE = {
    "pack203.py": (R203, "203", "e3f3c040e6b8bb5814e27ce4f31468af70fe4616a1681abbc329224cfb71bb81"),
    "train204.py": (R204, "204", "7ce01e6e5f7e94bb861305ebc524aca94f55a1c04f02c645a0bd26f6aa652a60"),
}

def git_read(commit,n,path):
    return subprocess.check_output(["git","--no-replace-objects","show",f"{commit}:lab/mind-free/{n}/{path}"],
                                   cwd=ROOT,env={**os.environ,"GIT_NO_LAZY_FETCH":"1","GIT_ALLOW_PROTOCOL":""})

def verify_files():
    manifest = git_read(R203,"203","data/manifest.json")
    if json.loads(manifest)!={k:{"rows":v[0],"sha256":v[1]} for k,v in DATA.items()}:
        raise ValueError("the pinned #203 manifest does not match")
    data={}
    for name,(count,digest) in DATA.items():
        b=git_read(R203,"203","data/"+name)
        if H(b)!=digest or len(b.splitlines())!=count: raise ValueError(name)
        data[name]=b
    code={}
    for name,(commit,n,digest) in CODE.items():
        b=git_read(commit,n,name)
        if H(b)!=digest: raise ValueError(name)
        code[name]=b
    lines={n:[json.loads(x) for x in b.decode().splitlines()] for n,b in data.items()}
    by={s:{r["case_id"]:r for r in lines[s+".jsonl"]} for s in ("train","validation","test")}
    ids=set(); families=set()
    for split, rows in by.items():
        fs={r["family_id"] for r in rows.values()}
        if list(rows.values())!=lines[split+".jsonl"] or ids.intersection(rows) or families.intersection(fs) or any(r["split"]!=split for r in rows.values()):
            raise ValueError("split leakage or duplicates")
        ids.update(rows); families.update(fs)
    quick=lines["quick.jsonl"]
    if len({r["case_id"] for r in quick})!=len(quick) or any(by["validation"].get(r["case_id"])!=r for r in quick):
        raise ValueError("bad quick subset")
    targets=lines["train_targets.jsonl"]
    if len(targets)!=len(by["train"]) or {r["case_id"] for r in targets}!=set(by["train"]):
        raise ValueError("train target alignment")
    del data["test.jsonl"]  # Build audit only; never in notebook, runtime or optimizer.
    return {**code,**data},H(manifest)

def build():
    files={n:(ROOT/n).read_bytes() for n in ("runtime.py","integration.py","models.json","fixtures.json","build.py")}
    payload,manifest_hash=verify_files()
    provenance={"schema":2,"brief_base":"7f52067868f66684344427d2b84f7f0b0e8907f9",
                "inputs_sha256":{n:H(b) for n,b in files.items()},
                "embedded":{n:{"sha256":H(b),"bytes":len(b)} for n,b in payload.items()},
                "components":{"203":R203,"204":R204},
                "data_manifest_203_sha256":manifest_hash,"test_excluded_sha256":DATA["test.jsonl"][1]}
    def cell(kind,name,s):
        c=dict(cell_type=kind,id=name,metadata={},source=s.splitlines(True))
        if kind=="code": c.update(outputs=[],execution_count=None)
        return c
    # ASCII armor split into readable-sized lines; reviewed sources can be extracted without exec.
    blobs=["PAYLOAD = {\n"]
    for n,b in payload.items():
        s=base64.b64encode(zlib.compress(b,9)).decode()
        blobs += [repr(n)+": (\n", *(repr(s[i:i+100])+"\n" for i in range(0,len(s),100)), "),\n"]
    blobs += ["}\n"]
    cells=[
        cell("markdown","intro","# AI World Mind · локальный пилот №202\nПо умолчанию три вымышленных smoke-фикстуры. Нет сети, установки, GPU и обучения. Остальные режимы требуют проверенной офлайн-среды. Временный диск может исчезнуть.\n"),
        cell("code","verified-inputs","PROVENANCE = "+repr(provenance)+"\nCASES = "+repr(json.loads(files["fixtures.json"]))+"\nMODELS = "+repr(json.loads(files["models.json"]))+"\n"+"".join(blobs)),
        cell("code","integration", files["integration.py"].decode()),
        cell("code","runtime", files["runtime.py"].decode()),
        cell("code","run","run_notebook(CASES, MODELS, PROVENANCE)\n")]
    nb=dict(cells=cells,metadata={"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"},
                "language_info":{"name":"python"}},nbformat=4,nbformat_minor=5)
    return (json.dumps(nb,ensure_ascii=False,indent=1)+"\n").encode()

if __name__=="__main__":
    p=argparse.ArgumentParser(); p.add_argument("--check",action="store_true"); p.add_argument("--extract-verified",type=Path)
    a=p.parse_args(); path=ROOT/"AI-World-Mind.ipynb"; b=build()
    if a.check or a.extract_verified:
        if not path.exists() or path.read_bytes()!=b: raise SystemExit("notebook differs")
    else: path.write_bytes(b)
    if a.extract_verified:
        a.extract_verified.mkdir()
        files,_=verify_files()
        for n,data in files.items(): (a.extract_verified/n).write_bytes(data)
    print(H(b))
