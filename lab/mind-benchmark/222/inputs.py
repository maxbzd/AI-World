"""Verify and consume only separate pinned inputs. No remote requests."""
import hashlib, json, os, sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
PINS={220:"ac3ca66679193fe14da33298b02f4372496a01bc",221:"4c5046bee7031674fdf60835a4f8c6cfc430b4cc",223:"083258e1223b164f519529d024f28e2b283484a9"}
FILES={"220/skill-trace.jsonl":"c10ece30d49d814e9cc91866f7ce53f1f4739ab7","221/public221.py":"e4df53cecadb064f24d8fb4ba847aefa343dd00f","221/lab221.py":"c05efd67cb0a56b8dcfd7355c1f1af3ab9f92732","223/worlds.jsonl":"fe4df1c9e057eb6d2f64171c6b71450fe97be880"}
def require(ok, msg):
    if not ok: raise ValueError(msg)
def packed(x): return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
def digest(x): return hashlib.sha256(packed(x).encode()).hexdigest()
def read(root, f):
    b=(root/f).read_bytes()
    require(hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()==FILES[f],"pinned input mismatch: "+f)
    return b
def prepare(root=None):
    root=Path(root or os.environ.get("BENCH222_INPUTS",HERE.parent/"inputs")).resolve()
    data={f:read(root,f) for f in FILES}
    # Load the already checked source BYTES rather than searching an untrusted PYTHONPATH.
    import types
    def load(name,file):
        m=types.ModuleType(name);m.__file__=str(root/file)
        exec(compile(data[file],m.__file__,"exec"),m.__dict__);return m
    backup=sys.modules.get("public221")
    try:
        sys.modules["public221"]=load("public221","221/public221.py")
        engine=load("host221","221/lab221.py")
    finally:
        if backup is None: sys.modules.pop("public221",None)
        else: sys.modules["public221"]=backup
    refs=[json.loads(l) for l in data["223/worlds.jsonl"].splitlines()]
    starts=[r for r in refs if r["intervention"]=="untreated source snapshot"]
    require(len(starts)==8 and len({r["before"] for r in starts})==8 and all(r["before"]==r["after"] for r in starts),"source snapshots")
    traces=[json.loads(l) for l in data["220/skill-trace.jsonl"].splitlines()]
    trace=next(r for r in traces if r["case_id"]=="night-note")
    event=next(e for e in trace["events"] if e["typed_primitive"]["kind"]=="message" and e["verdict"]=="confirmed" and e["reopened_state"])
    return engine,[(r["world_id"],r["before"]) for r in starts],event["event_hash"]
