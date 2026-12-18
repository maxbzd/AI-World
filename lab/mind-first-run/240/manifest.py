"""Recompute the manifest from pinned Git objects and the sanitized deliverable."""
import json,sys
from verify import *
TREE={
 BASE: ["core","Cargo.lock","data/world/kyiv-2019"],
 BENCH: [B+"probe.rs",B+"core.json"],
 STORES: ["core/src/stores"],
 CART: ["core/src/checkout"],
 PAY: ["core/src/payments"],
 SHIP: ["core/src/delivery","lab/internet-2027/143-delivery"],
 RET: ["core/src/returns","lab/internet-2027/145-returns"],
}
def manifest():
    inputs={}
    for rev,paths in TREE.items():
        rec={"root_tree":git("rev-parse",rev+"^{tree}").decode().strip(),"objects":{}}
        for p in paths:
            obj=git("rev-parse",rev+":"+p).decode().strip()
            typ=git("cat-file","-t",obj).decode().strip()
            # For a tree the digest covers names, modes and recursively addressed child hashes.
            rec["objects"][p]={"git_oid":obj,"type":typ,"object_content_sha256":sha(git("cat-file",typ,obj))}
        inputs[rev]=rec
    return dict(version=1,inputs=inputs,output_sha256={"evidence.json":sha((HERE/"evidence.json").read_bytes())},
                file_sha256={file:sha((HERE/file).read_bytes()) for file in ["verify.py","manifest.py","test_measure.py","market.rs","README.md"]})
if __name__=="__main__":
    value=manifest()
    if sys.argv[1:]==["--check"]:
        chk(json.loads((HERE/"manifest.json").read_text())==value,"manifest mismatch")
    else:print(json.dumps(value,indent=2,sort_keys=True))
