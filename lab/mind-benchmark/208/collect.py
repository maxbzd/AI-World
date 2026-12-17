"""Optional refresh. Uncredentialed GET of pinned public metadata and bounded text only.
No model imports, weight downloads or remote code. No owner credentials are read."""
import argparse, concurrent.futures, hashlib, json, pathlib, urllib.error, urllib.parse, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parent
LIMIT = 2_097_152

def read(url, limit=LIMIT):
    with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"AIWorld-208-metadata/1"}), timeout=35) as f:
        data=f.read(limit+1)
        if len(data)>limit: raise ValueError("size limit: "+url)
        return data

def h(algorithm, data):
    if algorithm=="git-blob-sha1": return hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
    if algorithm=="sha256": return hashlib.sha256(data).hexdigest()
    raise ValueError("unknown digest scheme")

def capture(plan):
    repo,rev=plan["repo"],plan["revision"]
    base=f"https://huggingface.co/{repo}"
    info_url=f"https://huggingface.co/api/models/{repo}/revision/{rev}?blobs=true"
    raw=json.loads(read(info_url))
    if raw["id"]!=repo or raw["sha"]!=rev: raise ValueError("Hub revision mismatch")
    if raw.get("private") or raw.get("disabled"): raise ValueError("unexpected nonpublic metadata")
    gated=bool(raw.get("gated"))
    card=raw.get("cardData") or {}
    lic=card.get("license") or None
    architecture=raw.get("config") or {}
    files=[]; docs={}; errors={}
    index_paths=[]; token_paths=[]; templates=[]
    for s in sorted(raw["siblings"],key=lambda x:x["rfilename"]):
        p=s["rfilename"]; l=s.get("lfs")
        rec={"path":p, "size":s["size"], "git_blob":s["blobId"],"algorithm":"sha256" if l else "git-blob-sha1","digest":l["sha256"] if l else s["blobId"],"byte_check":"publisher_metadata"}
        if l and s["size"]!=l["size"]: raise ValueError("LFS size")
        files.append(rec)
        name=pathlib.PurePosixPath(p).name
        if not "/" in p and (p.startswith("tokenizer") or p in {"vocab.json","merges.txt","special_tokens_map.json","added_tokens.json"}):token_paths.append(p)
        if p in ("chat_template.jinja","chat_template.json"):templates.append(p)
        if p.endswith(".safetensors.index.json"):index_paths.append(p)
    def selected(p):
        return p in ("README.md","LICENSE","config.json","tokenizer_config.json","chat_template.jinja","chat_template.json","generation_config.json") or p.endswith("adapter_config.json") or p in index_paths
    def fetch(rec):
        p=rec["path"]
        if not selected(p) or rec["size"]>LIMIT or (gated and p!="README.md"): return
        try: data=read(base+"/resolve/"+rev+"/"+urllib.parse.quote(p))
        except urllib.error.HTTPError as e:
            errors[p]="HTTP "+str(e.code);return
        if len(data)!=rec["size"] or h(rec["algorithm"],data)!=rec["digest"]:raise ValueError("actual byte mismatch "+repo+" "+p)
        docs[p]=data.decode("utf-8")
        rec.update(byte_check="verified_small_public_file",observed_sha256=h("sha256",data))
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(fetch,files))
    def parsed(p):return json.loads(docs.get(p,"{}"))
    cfg=parsed("config.json");tok=parsed("tokenizer_config.json")
    if not templates and tok.get("chat_template"):templates.append("tokenizer_config.json#chat_template")
    template_status="source_bytes_validated" if templates and all(p.split("#")[0] in docs for p in templates) else "not_validated"
    adapter=[]
    for f in files:
        if f["path"].endswith("adapter_config.json"):
            d=parsed(f["path"]);adapter.append({"path":f["path"],"declared_base":d.get("base_model_name_or_path"),"revision":d.get("revision"),"peft_type":d.get("peft_type"),"eligible_to_attach":False,"reason":"No independently pinned and validated exact parent + tokenizer + revision; no attachment tested."})
    shard_map={}
    for idx in index_paths:
        if idx in docs:shard_map[idx]=sorted(set(parsed(idx)["weight_map"].values()))
    model_card=docs.get("README.md","")
    return {**plan,"source":info_url,"card_url":base+"/blob/"+rev+"/README.md","license_link":card.get("license_link"),"advertised_license":lic,"terms":{"weights": "Apache-2.0 card label; retain applicable license, attribution, notices and modification notices before redistribution." if lic=="apache-2.0" else "Gemma-specific terms; restrictions and notices for use and derivative distribution need separate review.","adapters":"Separate derivative review of exact base, trainer input rights and notices; not cleared for publication.","redistribution_approved":False,"training_approved":False,"local_license_text_checked":"LICENSE" in docs,"card_bytes_checked":"README.md" in docs},"architecture":cfg.get("architectures",architecture.get("architectures")),"model_type":cfg.get("model_type",architecture.get("model_type")),"transformers_config_version":cfg.get("transformers_version"),"tokenizer":{"declared_class":tok.get("tokenizer_class"),"artifacts":token_paths,"templates":templates,"template_status":template_status},"parent_as_reported":card.get("base_model"),"training_parent_revision":None,"adapter_profiles":adapter,"index_shards":shard_map,"access":{"metadata":"public","gate":raw.get("gated"),"grant_verified":False,"weight_bytes_requested":False},"errors":errors,"files":files}

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--out",type=Path,required=True);args=parser.parse_args()
    plan=json.loads((ROOT/"plan.json").read_text())
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:profiles=list(pool.map(capture,plan["models"]))
    result={"schema_version":1,"brief":plan["base"],"scope":"provider metadata and explicitly listed small verified text bytes, no inference","profiles":profiles}
    args.out.write_text(json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2)+"\n")
if __name__=="__main__": main()
