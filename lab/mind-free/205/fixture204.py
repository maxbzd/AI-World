"""Check #204 tiny random Qwen model + adapter. Never use the fixture for a live decision."""
import argparse
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
import zipfile
from local_weights import attach,generator,offline,sha,FIX_REV

COMMIT="30d1d95ea8cacd3e07ecbe86d30795d5837b4e5f"

def main(src):
    # Copy exactly the reviewed source files through Git objects, not a mutable module on PYTHONPATH.
    import torch
    offline();torch.set_num_threads(1)
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        for name in ["train204.py","cpu_fixture.py"]:
            data=subprocess.check_output(["git","-C",str(src),"show",f"{COMMIT}:lab/mind-free/204/{name}"])
            (root/name).write_bytes(data)
        sys.path.insert(0,str(root))
        import cpu_fixture as f
        from train204 import Config,dataset_from,run,prefix
        ds=dataset_from(root/"data","0"*40,f.fixture_files(root/"data"))
        run(f.factory,ds,root/"run",Config(fixture=True,steps=4,accum=2,max_new=8),f.rule_fn,f.score_fn)
        z=root/"run"/"fixture-adapter.zip";h=sha(z.read_bytes())
        controls=[]
        def reject(label,fn):
            try:fn()
            except ValueError:controls.append(label);return
            raise AssertionError("unexpected success: "+label)
        base,tok=f.factory();same,_=f.factory()
        reject("wrong archive hash",lambda:attach(same,z,"0"*64,fixture=True))
        reject("fixture as real 4B",lambda:attach(same,z,h,fixture=False))
        with zipfile.ZipFile(z) as rd,zipfile.ZipFile(root/"wrong.zip","w") as wr:
            for name in rd.namelist():
                b=rd.read(name)
                if name=="manifest.json":
                    m=json.loads(b);m["tokenizer_revision"]="different";b=json.dumps(m).encode()
                wr.writestr(name,b)
        wrong=root/"wrong.zip"
        reject("tokenizer mismatch",lambda:attach(same,wrong,sha(wrong.read_bytes()),fixture=True))
        ada=attach(same,z,h,fixture=True)
        menus=[{"role":"system","content":"Return game reflection JSON."},{"role":"user","content":"A fictional baker wants a free afternoon."}]
        ids=torch.tensor([tok.apply_chat_template(menus,tokenize=True,add_generation_prompt=True,enable_thinking=False)])
        with torch.inference_mode():delta=(base(ids).logits-ada(ids).logits).abs().max().item()
        assert delta>0
        out={}
        for name,md in [("base",base),("adapter",ada)]:
            try:generator(md,tok)(menus,8);out[name]="valid"
            except (ValueError,UnicodeError):out[name]="rejected"
        print(json.dumps({"profile":"tiny random Qwen3, not 4B","local_real_generations":2,"game_schema":out,
          "max_logit_delta":delta,"negative_controls":controls,"external_calls":0},indent=2))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("repo204",type=Path);main(p.parse_args().repo204)
