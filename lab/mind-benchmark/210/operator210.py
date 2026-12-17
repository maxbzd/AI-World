"""Wire-compatible, OFFLINE-ONLY Kaggle client and durable job coordinator.

There is no network transport or auth loader. Generated SDK method names and
camelCase JSON are independently checked by sdk_conformance.py. Only mock
GPU time is modeled. This is NOT a runner for a real Kaggle account.
"""
import argparse
import contextlib
import dataclasses
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

import smoke207

HERE = Path(__file__).resolve().parent
MAX = 1024 * 1024
SUMMARY = b"method,status,count\nrules,ok,3\n"
CODE = b'{"cells":[],"metadata":{},"nbformat":4,"nbformat_minor":5}'
SOURCE = hashlib.sha256(CODE).hexdigest()
WAVE = "ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3"
API = "kernels.KernelsApiService"
REF = "synthetic/ai-world-210-demo"
SHAPE = "NvidiaTeslaP100"
TYPES = {"SaveKernel", "GetKernel", "GetKernelSessionStatus",
         "CancelKernelSession", "ListKernelSessionOutput"}

class Stop(ValueError):
    """Refused without claiming completion."""

def require(ok, why):
    if not ok:
        raise Stop(why)

def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()

def digest(b):
    return hashlib.sha256(b).hexdigest()

def decode(b):
    require(type(b) is bytes and len(b) <= MAX, "size")
    def pairs(values):
        result = dict(values)
        require(len(values) == len(result), "duplicate JSON field")
        return result
    def bad(_):
        raise Stop("nonfinite")
    return json.loads(b, object_pairs_hook=pairs, parse_constant=bad)

def source_bytes(key):
    notebook = decode(CODE)
    notebook["metadata"]["aiworld_run"] = key
    return canonical(notebook)

def integer(x):
    return type(x) is int

def version_query(version):
    require(integer(version) and version > 0, "version missing")
    owner, slug = REF.split("/")
    return {"userName": owner, "kernelSlug": slug, "versionLabel": f"v{version}"}

@dataclasses.dataclass(frozen=True)
class Ticket:
    job_key: str = "bench-210-demo"
    source_sha256: str = SOURCE
    approved_source: str = SOURCE
    approved_effective_sha256: str = digest(source_bytes("bench-210-demo"))
    revision: str = WAVE
    deadline: int = 1600
    max_gpu_seconds: int = 600
    available_gpu_seconds: int = 600
    hard_server_limit: bool = True
    private: bool = True
    gpu_devices: int = 1
    price_cents: int = 0
    mode: str = "simulation"

    def validate(self):
        require(self.mode == "simulation", "live admission disabled")
        require(type(self.job_key) is str and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", self.job_key) is not None, "key")
        require(self.revision == WAVE and self.source_sha256 == self.approved_source == SOURCE,
                "revision or audited bytes")
        require(self.approved_effective_sha256 == digest(source_bytes(self.job_key)), "unapproved effective notebook")
        require(self.hard_server_limit is True and self.private is True, "unverified limits/privacy")
        require(integer(self.gpu_devices) and self.gpu_devices == 1, "GPU missing/unverified")
        require(integer(self.price_cents) and self.price_cents == 0, "price unverified")
        require(integer(self.max_gpu_seconds) and 0 < self.max_gpu_seconds <= 600 and
                integer(self.available_gpu_seconds) and
                self.available_gpu_seconds >= self.max_gpu_seconds, "quota unverified")
        require(integer(self.deadline) and self.deadline > 0, "deadline")

class KaggleClient:
    """Concrete SDK request adapter. Disabled by default; transport is explicitly injected."""
    def __init__(self, transport=None):
        self.transport = transport

    def rpc(self, op, payload):
        require(type(self.transport) is LocalProtocol, "live transport disabled")
        require(op in TYPES, "unknown RPC")
        return decode(self.transport.call(API, op, canonical(payload)))

    def push(self, ticket, timeout):
        ticket.validate()
        require(integer(timeout) and 0 < timeout <= ticket.max_gpu_seconds, "invalid timeout")
        return self.rpc("SaveKernel", {"slug": REF, "newTitle": "AI World 210 Demo",
                        "language": "python", "kernelType": "notebook",
                        "text": source_bytes(ticket.job_key).decode(), "isPrivate": True, "enableGpu": True,
                        "enableInternet": False, "enableTpu": False,
                        "machineShape": SHAPE, "sessionTimeoutSeconds":timeout})

    def identity(self, version, source):
        req = version_query(version)
        response = self.rpc("GetKernel", req)
        meta, blob = response["metadata"], response["blob"]
        require(meta.get("ref") == REF and integer(meta.get("currentVersionNumber")) and
                meta["currentVersionNumber"] == version and meta.get("isPrivate") is True and
                blob.get("slug") == REF and digest(blob["source"].encode()) == source,
                "wrong source, privacy or version")
        return meta

    def status(self, version):
        res = self.rpc("GetKernelSessionStatus", version_query(version))
        require(not res.get("failureMessage"), "reported failure")
        return res["status"]

    def cancel(self, version, binding):
        # Binding is separate from SaveKernelResponse.kernelId. No binding = no RPC.
        require(type(binding) is dict and binding.get("ref") == REF and
                binding.get("version") == version and integer(binding.get("session")) and
                binding["session"] > 0, "missing session binding")
        require(not self.rpc("CancelKernelSession", {"kernelSessionId": binding["session"]})
                .get("errorMessage"), "cancel not confirmed")

    def fetch(self, version, expected, key):
        req = version_query(version)
        response = self.rpc("ListKernelSessionOutput", {**req, "pageSize": 3})
        require(not response.get("nextPageToken"), "unexpected pagination")
        entries = response["files"]
        require(type(entries) is list and len(entries) == 2 and
                {f["fileName"] for f in entries} == set(expected) == {"report.json","summary.csv"},
                "artifact allowlist")
        out = {}
        for f in entries:
            name = f["fileName"]
            require(f["url"] == f"fixture://{REF}/{version}/{name}", "unbound download")
            raw = self.transport.read(f["url"], MAX)
            require(0 < len(raw) <= MAX and digest(raw) == expected[name], "artifact digest")
            out[name] = raw
        return smoke207.validate(out["report.json"], out["summary.csv"], key, expected)

def output_files(key):
    # Frozen genuine CPU smoke REPORT from #202, transported as simulated output.
    # Adapt only the run key for this fixture; this is not a remote attestation.
    r = decode((HERE/"example-report.json").read_bytes())
    r["run_id"] = key
    return {"report.json":canonical(r), "summary.csv":SUMMARY}

def connect(path):
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma synchronous=FULL")
    return conn

class LocalProtocol:
    """Persisted imitation of service; no server/socket and NO real URL fetcher."""
    def __init__(self, root, key, fault=""):
        self.path = root/"fake-service.sqlite"
        self.key, self.fault = key, fault
        self.calls = []
        with contextlib.closing(connect(self.path)) as db, db:
            db.execute("create table if not exists remote(version integer primary key, body blob, state text)")

    def call(self, service, op, wire):
        self.calls.append(op)
        require(service == API and op in TYPES, "service/op")
        req = decode(wire)
        with contextlib.closing(connect(self.path)) as db:
            if op == "SaveKernel":
                require(req["isPrivate"] is True and req["enableInternet"] is False and
                        req["slug"] == REF and req["text"].encode()==source_bytes(self.key) and
                        0 < req["sessionTimeoutSeconds"] <= 600, "invalid submission")
                if self.fault == "lost-before": raise TimeoutError()
                with db:
                    v = db.execute("insert into remote(body,state) values(?,?)",
                                  (wire,"COMPLETE")).lastrowid
                if self.fault == "lost-after": raise TimeoutError()
                return canonical({"ref":REF,"kernelId":310,"versionNumber":v})
            if op == "CancelKernelSession":
                require(req == {"kernelSessionId":410}, "unknown session")
                with db:
                    db.execute("update remote set state='CANCEL_REQUESTED' where version=1")
                return canonical({})
            require(req.get("userName") == REF.split("/")[0] and
                    req.get("kernelSlug") == REF.split("/")[1] and req.get("versionLabel")=="v1",
                    "immutable version required")
            row=db.execute("select version,body,state from remote where version=1").fetchone()
            require(row, "remote identity unknown")
            if self.fault == "revoked": raise Stop("access revoked")
            if self.fault == "rate-limit": raise Stop("rate limited; stop without new submission")
            if op == "GetKernel":
                return canonical({"metadata":{"ref":REF,"isPrivate":self.fault!="public",
                       "currentVersionNumber":2 if self.fault=="foreign-version" else 1},
                       "blob":{"slug":REF,"source":"other" if self.fault=="foreign-source"
                               else decode(row["body"])["text"]}})
            if op == "GetKernelSessionStatus":
                return canonical({"status":self.fault.upper() if self.fault in
                                  {"running","queued","error"} else row["state"]})
            files=[{"fileName":k,"url":f"fixture://{REF}/1/{k}"} for k in ("report.json","summary.csv")]
            if self.fault=="extra": files.append(dict(files[0]))
            if self.fault=="missing": files.pop()
            if self.fault=="wrong-url": files[0]["url"]="fixture://unexpected/report.json"
            return canonical({"files":files,"nextPageToken":"next" if self.fault=="page" else ""})

    def read(self, url, limit):
        require(url.startswith(f"fixture://{REF}/1/"), "download origin")
        with contextlib.closing(connect(self.path)) as db:
            row=db.execute("select body from remote where version=1").fetchone()
            key=decode(decode(row[0])["text"].encode())["metadata"]["aiworld_run"]
        files=output_files("stale-run" if self.fault=="stale" else key)
        value=files[url.rsplit("/",1)[1]]
        return b"bad" if self.fault=="corrupt" else value[:limit+1]

    def binding(self):
        # Synthetic owner-side lookup, NOT a public Kaggle endpoint/capability.
        if self.fault=="no-session": return None
        return {"ref":REF, "version":1,"session":410}
