"""Prepare local inputs ONLY from an existing Git object database (must hold the pinned revisions)."""
from pathlib import Path
import hashlib, os, subprocess, sys
PINS={
"up234.py":("0ef6de0613cd7eaae858d6bc3db954500307cfec","lab/mind-first-run/234/run.py","f1f53e031210d562f0fc70a111a9e568cc8638e5c6f41666df2d8ce303b77a31"),
"rule209.py":("90e62743041c8d3593af5984a1c852957359f6ee","lab/mind-benchmark/209/frozen_rule.py","bdd7edf6022317cc0815c15e5d66dbf9714476c48aadfc7188b3ce02bc71def9"),
"pack203.py":("522d9169de703aadf66ebd86b2e2e42409e6036b","lab/mind-free/203/pack203.py","e3f3c040e6b8bb5814e27ce4f31468af70fe4616a1681abbc329224cfb71bb81"),
"public.jsonl":("45e4cb9fc1c4dc345bd98eec875961f9880f5393","lab/mind-benchmark/212/public.jsonl","409936dd9ded2381cbb2c98230b07afee36111f86c8611d48ba0fc8330d8af08"),
}
if __name__=="__main__":
    repo,out=map(Path,sys.argv[1:]);out.mkdir(exist_ok=False)
    for name,(rev,p,sha) in PINS.items():
        b=subprocess.check_output(["git","-C",str(repo),"cat-file","blob",rev+":"+p],env={**os.environ,"GIT_NO_LAZY_FETCH":"1","GIT_TERMINAL_PROMPT":"0"})
        if hashlib.sha256(b).hexdigest()!=sha:raise ValueError("wrong source "+name)
        (out/name).write_bytes(b)
