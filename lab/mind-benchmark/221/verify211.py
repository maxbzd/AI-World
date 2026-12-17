"""Check manifest, data and coverage with exactly the agreed #211 implementation."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
PINS={"bench211.py":"d268359d4388c1fb13bd1ac12e90f6fa60ec11f6",
      "schemas/manifest.json":"b94d3d88540a2c81b0bbbe27506b81caae509d8d",
      "schemas/coverage.json":"b75a2c4e82a6eb7f04767852771a9bab6a1b29f0"}
def check(root):
    for name,pin in PINS.items():
        raw=(root/name).read_bytes()
        if hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()!=pin:
            raise ValueError("wrong #211 blob: "+name)
    spec=importlib.util.spec_from_file_location("pinned211",root/"bench211.py")
    bench=importlib.util.module_from_spec(spec); spec.loader.exec_module(bench)
    manifest=bench.decode((HERE/"manifest.json").read_text(encoding="utf8"))
    bench.check(bench.schema("manifest"),manifest)
    for f in manifest["files"]:
        data=(HERE/f["path"]).read_bytes()
        if len(data)!=f["bytes"] or hashlib.sha256(data).hexdigest()!=f["sha256"]:
            raise ValueError("artifact mismatch: "+f["path"])
    rows=bench.rows("coverage",(HERE/"coverage.jsonl").read_bytes())
    if [r["check_id"] for r in rows]!=["21.1","21.2","21.3","21.4"]:raise ValueError("atlas coverage")
    print("validated pinned #211: manifest,",len(manifest["files"]),"files, 4 coverage rows")
if __name__=="__main__":
    if len(sys.argv)!=2:sys.exit("usage: python3 -B verify211.py /path/to/pinned/lab/mind-benchmark/211")
    try:check(Path(sys.argv[1]))
    except (OSError,ValueError) as exc:print(exc,file=sys.stderr);sys.exit(2)

