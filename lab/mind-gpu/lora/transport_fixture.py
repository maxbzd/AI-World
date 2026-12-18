"""Make an unmistakably synthetic, local-only *transport* example. Never load it into a base."""
import argparse
from pathlib import Path
import struct
from contract import HERE, artifact, canon, loadjson, peft_config, save


def make(root):
    root.mkdir(mode=0o700)
    p=loadjson(HERE/"profiles.json")["0.5B"]
    plan=dict(run_id="lora-"+"a"*24,recipe_sha256="a"*64,code_sha="b"*40,
              base_model={k:p[k] for k in ("repo_id","revision")},
              data={"train_sha256":"c"*64,"validation_sha256":"d"*64},adapter_type="qlora")
    header={}
    for i,(mod,side) in enumerate((m,s) for m in ("q_proj","v_proj") for s in ("A","B")):
        key="base_model.model.model.layers.0.self_attn."+mod+".lora_"+side+".weight"
        header[key]={"dtype":"F32","shape":[8,8],"data_offsets":[i*256,(i+1)*256]}
    hdr=canon(header).encode();hdr+=b" "*((-len(hdr))%8)
    (root/"adapter_model.safetensors").write_bytes(struct.pack("<Q",len(hdr))+hdr+b"\0"*1024)
    save(root/"adapter_config.json",peft_config(p))
    save(root/"metrics.json",{"synthetic_transport_fixture":True,"training_was_not_run":True})
    save(root/"artifact_manifest.json",artifact(plan,root,synthetic=True))

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("new_private_path",type=Path)
    make(parser.parse_args().new_private_path)
