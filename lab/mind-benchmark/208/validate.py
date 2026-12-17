"""Offline consumer CLI. No model code or checkpoint deserialization."""
import argparse, hashlib, json, re, sys
from pathlib import Path, PurePosixPath
ROOT=Path(__file__).resolve().parent
class Invalid(ValueError): pass
def need(x,msg):
    if not x: raise Invalid(msg)
def unique(pairs):
    d={}
    for k,v in pairs:
        need(k not in d,"duplicate JSON key");d[k]=v
    return d
def load(p):
    return json.loads(p.read_text(encoding="utf-8"),object_pairs_hook=unique,parse_constant=lambda x:bad("invalid number"))
def bad(msg):raise Invalid(msg)
def hexval(s,n):return isinstance(s,str) and re.fullmatch("[a-f0-9]{"+str(n)+"}",s) is not None
def safe(p):return isinstance(p,str) and bool(p) and not any(x in ("",".","..") for x in p.split("/")) and not any(ord(c)<32 or c in "\\:" for c in p)
def sha(d):return hashlib.sha256(d).hexdigest()
def blob(d):return hashlib.sha1(b"blob "+str(len(d)).encode()+b"\0"+d).hexdigest()
def bykey(rows,k):
    d={r[k]:r for r in rows};need(len(d)==len(rows),"duplicate "+k);return d
def check_binding(expected,observed):
    for k,n in [("base_revision",40),("tokenizer_sha256",64),("adapter_sha256",64)]:
        need(hexval(expected.get(k),n) and observed.get(k)==expected[k],"unbound or different "+k)
    need(bool(expected.get("base_repo")) and expected["base_repo"]==observed.get("base_repo"),"wrong base repository")
    need(expected.get("rights_reviewed") is True and observed.get("rights_reviewed") is True,"binding rights unknown")
def validate_registry(reg,plan,witness,pilot):
    need(type(reg["schema_version"]) is int and reg["schema_version"]==1 and reg["brief"]==plan["base"],"wrong version/base")
    approved=bykey(plan["models"],"repo");observed=bykey(reg["profiles"],"repo");wit=bykey(witness,"repo")
    need(set(approved)==set(observed)==set(wit),"registry incomplete")
    for repo,p in observed.items():
        src=approved[repo];w=wit[repo]
        need(all(p.get(k)==v for k,v in src.items()),"plan mismatch "+repo)
        need(hexval(p["revision"],40) and p["revision"]==w["revision"],"revision mismatch")
        need(p["advertised_license"]==src["expected_license"] in {"gemma","apache-2.0"},"terms conflict")
        need(p["terms"]["redistribution_approved"] is False and p["terms"]["training_approved"] is False,"unsupported approval")
        need(p["access"]["weight_bytes_requested"] is False and p["access"]["grant_verified"] is False,"unsupported evidence")
        need(p["architecture"]==w["architecture"] and p["model_type"]==w["model_type"] and p["tokenizer"]["artifacts"],"architecture differs from independent listing")
        need(p["access"]["gate"]==w["gate"] and p["advertised_license"]==w["license"],"gate/license differs from independent listing")
        if w["template_confirmed"]:
            need(p["tokenizer"]["templates"]==[w["template_confirmed"]],"wrong native template")
        for template in p["tokenizer"]["templates"]:
            need(template in {"chat_template.jinja","chat_template.json","tokenizer_config.json#chat_template"},"not a native template path")
        need(p["training_parent_revision"] is None,"cannot infer training parent commit")
        files=bykey(p["files"],"path"); pairs=[[q,f["size"],f["git_blob"]] for q,f in sorted(files.items())]
        need(pairs==w["files"],"inventory differs from independent listing")
        for q,f in files.items():
            need(safe(q) and type(f["size"]) is int and f["size"]>=0 and hexval(f["git_blob"],40),"invalid file record")
            if f["algorithm"]=="sha256":
                need(hexval(f["digest"],64),"LFS SHA-256 required")
                pointer=("version https://git-lfs.github.com/spec/v1\noid sha256:"+f["digest"]+"\nsize "+str(f["size"])+"\n").encode()
                need(blob(pointer)==f["git_blob"],"LFS pointer does not bind content digest")
            else:
                need(f["algorithm"]=="git-blob-sha1" and f["digest"]==f["git_blob"],"Git blob digest mismatch")
            need(f["byte_check"] in {"publisher_metadata","verified_small_public_file"},"unknown status")
            if f["byte_check"]=="verified_small_public_file":
                need(hexval(f.get("observed_sha256"),64) and f["size"]<=2097152 and not q.endswith((".safetensors",".pt",".bin",".pth")),"false receipt for weights")
            else:need("observed_sha256" not in f,"false local hash claim")
        for idx,shards in p["index_shards"].items():
            need(idx in files and bool(shards) and all(s in files and s.endswith(".safetensors") for s in shards),"missing indexed shard")
        expected_tokens=sorted(q for q in files if "/" not in q and (q.startswith("tokenizer") or q in {"vocab.json","merges.txt","special_tokens_map.json","added_tokens.json"}))
        need(sorted(p["tokenizer"]["artifacts"])==expected_tokens,"tokenizer files incomplete")
        for q in p["tokenizer"]["artifacts"]+p["tokenizer"]["templates"]:
            need(q.split("#")[0] in files,"missing tokenizer/template")
        expected_adapters=sorted(q for q in files if q.endswith("adapter_config.json"))
        need(sorted(ad["path"] for ad in p["adapter_profiles"])==expected_adapters,"adapter profile missing")
        for ad in p["adapter_profiles"]:need(ad["eligible_to_attach"] is False,"unbound adapter")
        for old in pilot.values():
            if old.get("repo")!=repo:continue
            need(old["revision"]==p["revision"],"pilot drift")
            for q,f in old["files"].items():
                need(q in files and files[q]["size"]==f["size"] and files[q]["digest"]==f["digest"],"pilot file drift")
    return observed
def verify_bytes(directory, records):
    root=Path(directory)
    need(root.is_dir() and not root.is_symlink(),"snapshot directory absent/symlink")
    paths={f["path"] for f in records}
    for f in records:
        q=f["path"];need(safe(q),"unsafe relative path")
        fp=root
        for part in PurePosixPath(q).parts:
            fp=fp/part;need(not fp.is_symlink(),"snapshot contains symlink")
        need(fp.is_file() and fp.stat().st_size==f["size"],"missing or wrong size: "+q)
        alg=f["algorithm"];need(alg in {"sha256","git-blob-sha1"},"bad digest algorithm")
        h=hashlib.sha256() if alg=="sha256" else hashlib.sha1(b"blob "+str(f["size"]).encode()+b"\0")
        with fp.open("rb") as s:
            for b in iter(lambda:s.read(1024*1024),b""):h.update(b)
        need(h.hexdigest()==f["digest"],"content digest mismatch: "+q)
    for fp in root.rglob("*"):
        need(not fp.is_symlink() and (fp.is_dir() or fp.relative_to(root).as_posix() in paths),"unexpected file or link")
    return len(records)
def eligibility(reg):
    entries=[]
    for p in reg["profiles"]:
        blocked=["full_pinned_snapshot_bytes_unverified","runtime_not_tested","quality_not_measured","training_and_distribution_rights_not_cleared"]
        if p["access"]["gate"]:blocked.append("access_not_granted")
        if p["role"]=="embedding":blocked.append("not_a_generation_candidate")
        if p["tier"]=="family_comparison_only":blocked.append("causal_training_parent_not_established")
        if p["adapter_profiles"]:blocked.append("bundled_adapter_training_revision_unproven")
        if p["tokenizer"]["template_status"]!="source_bytes_validated" and p["role"]=="generation":blocked.append("template_not_validated")
        entries.append({"repo":p["repo"],"revision":p["revision"],"tier":p["tier"],"metadata_profile":True,"generation_approved":False,"adapter_attachment_approved":False,"training_approved":False,"quality_rank":None,"blockers":blocked})
    return {"schema_version":1,"metadata_only":True,"profiles":entries}
def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--snapshot",type=Path);parser.add_argument("--repo");parser.add_argument("--revision");parser.add_argument("--eligibility",action="store_true");a=parser.parse_args(argv)
    try:
        reg=load(ROOT/"registry.json");p=validate_registry(reg,load(ROOT/"plan.json"),load(ROOT/"hub-witness.json"),load(ROOT/"pilot202.json"))
        if a.snapshot or a.repo or a.revision:
            need(a.snapshot and a.repo in p and p[a.repo]["revision"]==a.revision,"snapshot requires exact known repo and revision")
            count=verify_bytes(a.snapshot,p[a.repo]["files"]);print(json.dumps({"verified_files":count,"inference_tested":False,"execution_approved":False}))
        elif a.eligibility:print(json.dumps(eligibility(reg),sort_keys=True,indent=2))
        else:
            need(load(ROOT/"eligibility.json")==eligibility(reg),"eligibility not reproduced")
            print(json.dumps({"profiles":len(p),"files":sum(len(z["files"]) for z in p.values()),"weight_payloads_verified":0,"scope":"inventory, not execution"}))
    except (OSError,ValueError,KeyError,TypeError) as e:
        print("INVALID:",str(e),file=sys.stderr);return 2
    return 0
if __name__=="__main__":raise SystemExit(main())
