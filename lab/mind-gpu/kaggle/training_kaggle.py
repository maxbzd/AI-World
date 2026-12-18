"""Kaggle training preparation. No authenticated session, no mutation entry point."""
import argparse
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import json
import os
import re
import sqlite3
import subprocess
import sys
import types

UPSTREAM = "f679768bdafa25647ccbf1610b10144d36ec92fb"
UPPATH = "lab/mind-first-run/235/transport235.py"
UPHASH = "cba222fe3b72e237b77dc5497ef45b7f9206ff78bbfaa1ac103ef8f3ea9ef88b"
CAP = {"artifact_manifest.json": 16384, "metrics.json": 2**20,
       "adapter_config.json": 65536, "adapter_model.safetensors": 128*2**20}
TRIAL = "ai-world-first-private-training"
H64 = re.compile("[a-f0-9]{64}")
H40 = re.compile("[a-f0-9]{40}")
LABEL = re.compile("[A-Za-z0-9][A-Za-z0-9._-]{0,95}")
REF = re.compile("[a-z0-9][a-z0-9-]{0,62}/[a-z0-9][a-z0-9-]{0,99}")
MODEL = re.compile("[a-z0-9-]+/[a-z0-9-]+/[a-z0-9-]+/[a-z0-9-]+/[1-9][0-9]*")
gitsha = lambda raw: sha256(raw).hexdigest()

class Refused(ValueError):
    pass

def check(x, reason):
    if not x:
        raise Refused(reason)

def match(rx, v):
    return type(v) is str and rx.fullmatch(v) is not None

def keys(x, names):
    return type(x) is dict and set(x) == set(names.split())

def encode(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()

def source235(path=None):
    # Import the verified bytes, not a module of the same name from PYTHONPATH.
    if path is None:
        p = subprocess.run(["git", "--no-lazy-fetch", "show", UPSTREAM + ":" + UPPATH], capture_output=True,
                           timeout=15, env={**os.environ, "GIT_NO_LAZY_FETCH":"1", "GIT_TERMINAL_PROMPT":"0"})
        check(p.returncode == 0, "exact #235 Git object missing; hydrate the approved commit first")
        data = p.stdout
    else:
        with open(path,"rb") as f:
            data = f.read(65537)
    check(gitsha(data) == UPHASH, "unverified #235 source")
    m = types.ModuleType("transport235_pinned")
    exec(compile(data, UPPATH, "exec"), m.__dict__)
    return m

def spec(s):
    check(keys(s,"run_id base_model data code_sha recipe_sha256 adapter_type ref model_attachment data_attachment runner_sha256 timeout_seconds devices"), "unexpected training plan")
    check(match(LABEL,s["run_id"]) and match(H40,s["code_sha"]) and match(H64,s["recipe_sha256"])
          and match(H64,s["runner_sha256"]) and s["adapter_type"] in ("lora","qlora"), "invalid run or training revision")
    b,d = s["base_model"], s["data"]
    check(keys(b,"repo_id revision") and type(b["repo_id"]) is str and len(b["repo_id"].split("/")) == 2
          and all(match(LABEL,t) and t not in (".","..") for t in b["repo_id"].split("/")) and match(H40,b["revision"]), "unpinned base")
    check(keys(d,"train_sha256 validation_sha256") and all(match(H64,h) for h in d.values())
          and d["train_sha256"] != d["validation_sha256"], "unbound data")
    check(match(REF,s["ref"]) and match(REF,s["data_attachment"]) and match(MODEL,s["model_attachment"]), "attachment or destination")
    check(type(s["timeout_seconds"]) is int and 2 <= s["timeout_seconds"] <= 1800
          and type(s["devices"]) is int and 1 <= s["devices"] <= 2, "requested resource ceiling")
    return s

def review_wire(u,t,s,script):
    spec(s)
    # #235 supplies trusted privacy/shape/timeout serialization; override ONLY dataset attachment.
    raw = t.review_private(s["ref"],script,s["runner_sha256"],s["model_attachment"],s["timeout_seconds"])
    fields = u.obj(raw)
    fields["datasetDataSources"] = [s["data_attachment"]]
    req = t._prepare("SaveKernel", t._typed("SaveKernel", fields))
    check(u.obj(req.body) == fields,"lossy training wire")
    return req.body  # never a sendable client/request

def admission(s=None):
    requested = None if s is None else spec(s)["timeout_seconds"] * s["devices"]
    return {"state":"NO_SUBMIT","live_send_enabled":False,"requested_max_device_seconds":requested,
            "approved_spend_usd":0,"remaining_free_seconds":None,"verified_effective_timeout_seconds":None,
            "confirmed_device_count":None,"confirmed_charge_upper_bound_usd":None,"session_binding":None,
            "provider_spend_observed_usd":None,"this_tool_remote_jobs":0,
            "blockers":["preparation only: no owner admission for cloud training",
                        "no independent current private-destination, quota, free-only and effective device/timeout evidence",
                        "no verified kernel-version to cancellable compute-session mapping",
                        "no independent provider-authenticated manifest provenance or activated durable mutation service"]}

class Ledger:
    """One permanent first-training slot in one trusted shared DB; never releases an ambiguous intent."""
    def __init__(self,path):
        self.path = os.fspath(path)
        check(self.path not in ("",":memory:") and not self.path.startswith("file:"),"persistent ledger required")
    def db(self):
        c = sqlite3.connect(self.path, timeout=10)
        c.execute("pragma synchronous=FULL")
        c.execute("create table if not exists training(k text primary key, plan text not null, wire text not null)")
        return c
    def reserve(self, s, wire):
        spec(s)
        with closing(self.db()) as c, c:
            try:
                c.execute("insert into training values(?,?,?)",(TRIAL,gitsha(encode(s)),gitsha(wire)))
            except sqlite3.IntegrityError:
                raise Refused("slot already reserved: reconcile only") from None
    def verify(self,s,wire):
        with closing(self.db()) as c:
            row=c.execute("select plan,wire from training where k=?",(TRIAL,)).fetchone()
        check(row == (gitsha(encode(spec(s))),gitsha(wire)),"quarantine: unbound intent")

def ticket(u,ledger,s,wire,save_reply):
    ledger.verify(s,wire)
    check(save_reply is not None,"unknown immutable version: quarantine; never re-submit")
    meta=u.Transport.saved_version(save_reply,s["ref"])
    return {"provider":"kaggle","intent_id":s["run_id"],"job_spec_sha256":gitsha(encode(s)),
            "remote_job_id":s["ref"]+"/v"+str(meta["version"]),"remote_session_id":None,
            "private":None,"state":"version_observed_not_admitted","result_sha256":None,"actual_cost":None,
            "evidence_kind":"synthetic","version":meta["version"],"kernel_id":meta["kernel_id"],
            "wire_sha256":gitsha(wire)}

def manifest(u, raw, s):
    m=u.obj(raw)
    check(keys(m,"schema_version run_id base_model data code_sha recipe_sha256 adapter_type measurements files")
          and type(m["schema_version"]) is int and m["schema_version"]==1, "artifact manifest v1")
    check(all(m[k]==s[k] for k in ("run_id","base_model","data","code_sha","recipe_sha256","adapter_type")),
          "foreign training run/data/model/recipe")
    check(keys(m["measurements"],"status cost_status") and all(match(LABEL,v) for v in m["measurements"].values()),
          "measurement status")
    rows=m["files"]
    check(type(rows) is list and len(rows)==3 and all(keys(r,"name size_bytes sha256") for r in rows),"unexpected output set")
    check(all(type(r["name"]) is str and r["name"] in CAP and r["name"]!="artifact_manifest.json" and
              type(r["size_bytes"]) is int and 0 < r["size_bytes"] <= CAP[r["name"]] and
              match(H64,r["sha256"]) for r in rows),"file descriptor")
    by_name={r["name"]:r for r in rows}
    check(set(by_name)==set(CAP)-{"artifact_manifest.json"},"missing/duplicate artifact")
    return by_name

def collect(u,t,ledger,s,wire,save_reply,witness,download,destination):
    """In-process commissioning only. All bytes come from a private, version-pinned read interface.
    witness is OUT OF BAND relative to output files. This code implements no live witness source."""
    import tempfile
    from urllib.parse import urlsplit
    receipt=ticket(u,ledger,s,wire,save_reply)
    ver=receipt["version"]
    check(type(witness) is dict and keys(witness,"evidence_kind ref version kernel_id session_id job_spec_sha256 wire_sha256 manifest_sha256")
          and witness["evidence_kind"]=="synthetic" and witness["ref"]==s["ref"]
          and type(witness["version"]) is int and witness["version"]==ver
          and type(witness["kernel_id"]) is int and witness["kernel_id"]==receipt["kernel_id"]
          and type(witness["session_id"]) is int and 0<witness["session_id"]<=2**53-1
          and witness["job_spec_sha256"]==receipt["job_spec_sha256"] and witness["wire_sha256"]==receipt["wire_sha256"]
          and match(H64,witness["manifest_sha256"]), "unbound independent result witness")
    t.identity(s["ref"],ver,s["runner_sha256"])
    check(t.status(s["ref"],ver)=="COMPLETE","not completed")
    out=t.query("ListKernelSessionOutput",{**u.immutable(s["ref"],ver),"pageSize":5})
    rows=out.get("files")
    check(not out.get("nextPageToken") and type(rows) is list and len(rows)==4 and
          all(type(r) is dict and type(r.get("fileName")) is str and type(r.get("url")) is str for r in rows)
          and {r["fileName"] for r in rows}==set(CAP),"unexpected provider files or page")
    urls={r["fileName"]:r["url"] for r in rows}
    for v in urls.values():
        check(len(v)<=8192 and all(33<=ord(c)<127 for c in v) and "\\" not in v,"invalid output location")
        p=urlsplit(v)
        check(p.scheme=="https" and p.netloc=="storage.googleapis.com" and len(p.path)>1 and not p.fragment,"unexpected output origin")
    check(len(set(urls.values()))==4,"duplicate location")
    dest=Path(destination)
    # destination is a private operator-owned, same-filesystem root. No partial artifact is visible.
    check(dest.is_dir() and not dest.is_symlink() and not(dest.stat().st_mode & 0o077),"require private result root")
    result_root=dest/witness["manifest_sha256"]
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        tmp=Path(tmp)
        def fetch(name,limit,expected):
            path=tmp/name
            # Downloader writes only bounded bytes into our local descriptor; never executes them.
            with path.open("xb") as f:
                size,digest=download(urls[name],f,limit)
            check(type(size) is int and 0<size<=limit and path.stat().st_size==size and digest==expected,"result bytes/digest mismatch")
            return path
        mp=fetch("artifact_manifest.json",CAP["artifact_manifest.json"],witness["manifest_sha256"])
        descriptors=manifest(u,mp.read_bytes(),s)
        for name,r in descriptors.items():
            f=fetch(name,r["size_bytes"],r["sha256"])
            check(f.stat().st_size==r["size_bytes"],"truncated result")
        # A retry always revalidates all bytes and compares any already-published local files.
        # Crash-safe local handoff: fsync each object before an atomic publish and its parent afterwards.
        for staged in tmp.iterdir():
            with staged.open("rb") as fh: os.fsync(fh.fileno())
        syncdir(tmp)
        try:
            os.rename(tmp,result_root)
        except OSError:
            if not (result_root.exists() or result_root.is_symlink()): raise
            # Another collector may have committed the same content during this download.
            check(not result_root.is_symlink() and result_root.is_dir() and {p.name for p in result_root.iterdir()}==set(CAP),"unsafe cache")
            for f in tmp.iterdir():
                other=result_root/f.name
                check(not other.is_symlink() and other.is_file() and equal(other,f),"cached file mismatch")
        syncdir(dest)
    return {**receipt,"private":True,"remote_session_id":str(witness["session_id"]),
            "result_sha256":witness["manifest_sha256"],"state":"synthetic_result_verified"}

def syncdir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)

def equal(a,b):
    if a.stat().st_size!=b.stat().st_size: return False
    with a.open("rb") as x,b.open("rb") as y:
        while True:
            block=x.read(65536)
            if block!=y.read(65536): return False
            if not block: return True

def downloader(factory):
    """Trusted transport factory: brand-new anonymously mounted session (offline adapter in this phase)."""
    from time import monotonic
    def read(url,out,limit):
        with factory() as client:
            client.trust_env=False
            check(not client.auth and not client.cookies and not client.proxies and
                  not ({"authorization","cookie","proxy-authorization"} & set(map(str.lower,client.headers))), "not an anonymous downloader")
            check(client.get_adapter(url).max_retries.total==0,"unexpected retries")
            start=monotonic()
            with client.get(url,stream=True,timeout=(4,5),allow_redirects=False,verify=True,
                            headers={"Accept-Encoding":"identity"}) as r:
                check(r.status_code==200 and r.headers.get("Content-Encoding","identity").lower()=="identity","download refused")
                n=r.headers.get("Content-Length")
                check(n is None or (len(n)<=10 and n.isascii() and n.isdigit() and 0<int(n)<=limit),"reported file size")
                h=sha256(); size=0
                for part in r.iter_content(65536):
                    size+=len(part)
                    check(size<=limit and monotonic()-start<120,"stream limit")
                    h.update(part); out.write(part)
                check(size>0 and (n is None or int(n)==size) and monotonic()-start<120,"truncated/expired")
                return size,h.hexdigest()
    return read

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=["plan","submit","rehearse"])
    p.add_argument("--upstream",help="local #235 source, always SHA-256 verified")
    p.add_argument("--spec",help="training plan JSON, never a credential")
    p.add_argument("--runner",help="already audited offline script; its bytes must match the plan")
    p.add_argument("--state-dir",help="private directory for persistent synthetic state")
    p.add_argument("--lose-reply",action="store_true")
    a=p.parse_args(argv)
    if a.action!="rehearse":
        if a.action=="plan" and (a.spec or a.runner):
            if not (a.spec and a.runner): p.error("--spec and --runner required together")
            u=source235(a.upstream)
            with open(a.spec,"rb") as f:
                raw=f.read(16385)
            check(0<len(raw)<=16384,"plan size")
            s=spec(u.obj(raw))
            with open(a.runner,"rb") as f:
                script=f.read(u.SOURCE_LIMIT+1)
            from rehearsal import isolated,denied
            with isolated(denied) as session:
                wire=review_wire(u,u.Transport(session),s,script)
            report={**admission(s),"job_spec_sha256":gitsha(encode(s)),"wire_sha256":gitsha(wire),
                    "runner_sha256":s["runner_sha256"],"data":s["data"]}
        else:
            report=admission()
        print(json.dumps(report,sort_keys=True))
        return 2
    if not a.state_dir: p.error("--state-dir required for rehearsal")
    from rehearsal import demo
    print(json.dumps(demo(source235(a.upstream),Path(a.state_dir),a.lose_reply),sort_keys=True))
    return 0

if __name__=="__main__":
    try: sys.exit(main())
    except (ValueError,OSError,sqlite3.Error) as exc:
        print(json.dumps({"state":"STOP","type":type(exc).__name__,"reason":"local verification failed; do not resubmit"}))
        sys.exit(2)
