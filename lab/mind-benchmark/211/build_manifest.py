"""Maintainer utility, not used for consuming untrusted bundles."""
from pathlib import Path
import hashlib
import json
import sys
from bench211 import HERE, NAMES
REF="ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3"
def make(root, paths, stage):
    files=[]
    for path in sorted(paths):
        b=path.read_bytes()
        files.append(dict(path=path.relative_to(root).as_posix(),sha256=hashlib.sha256(b).hexdigest(),bytes=len(b)))
    m=dict(schema_version="2.0.0",producer="AI World agent 211",created_at="2026-12-17T21:25:00+00:00",
           inputs=[dict(source="benchmark brief",sha=REF)]+[dict(source="pilot "+n,sha=sha) for n,sha in [
           ("202","3ea7ee13f0ee1651f95268ff6c7475030a2e990a"),("203","522d9169de703aadf66ebd86b2e2e42409e6036b"),
           ("204","30d1d95ea8cacd3e07ecbe86d30795d5837b4e5f"),("207","5e2e90e67acb47e11261de082512ad96957df174")]],
           files=files,stage=stage,limits="8 MiB/file, 20k rows/file, offline CPU",environment="lab",
           command="python3 -B -m unittest -v test211",scope="Format evidence on open synthetic data only",
           blockers=["No private final, model evaluation, game integration or remote launch."])
    (root/"manifest.json").write_text(json.dumps(m,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
if __name__=="__main__":
    fx=HERE/"fixtures"/"bundle"
    make(fx,[fx/(n+".jsonl") for n in NAMES],"public-fixture")
    make(HERE,[p for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p!=HERE/"manifest.json"],"lab")
