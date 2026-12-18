"""Offline provider double. It never imports Kaggle credentials or opens sockets."""
from contextlib import closing
import io
import json
from pathlib import Path
import sqlite3

import requests
from requests.adapters import HTTPAdapter

from training_kaggle import (CAP, Ledger, Refused, admission, check, collect, downloader,
                             encode, gitsha, review_wire, ticket)

SCRIPT=b"# synthetic integration fixture; not a trainer\n"
PLAN={"run_id":"fixture-train-001","base_model":{"repo_id":"synthetic/tiny","revision":"1"*40},
      "data":{"train_sha256":"2"*64,"validation_sha256":"3"*64},
      "code_sha":"4"*40,"recipe_sha256":"5"*64,"adapter_type":"lora",
      "ref":"synthetic/ai-world-training","model_attachment":"synthetic/base/transformers/fake/1",
      "data_attachment":"synthetic/situations","runner_sha256":gitsha(SCRIPT),
      "timeout_seconds":600,"devices":2}

class Tap(HTTPAdapter):
    def __init__(self, fn):
        super().__init__(max_retries=0)
        self.fn=fn
        self.calls=[]
    def send(self, request, **kwargs):
        self.calls.append((request,kwargs))
        code,data,headers=self.fn(request)
        r=requests.Response()
        r.status_code=code; r.raw=io.BytesIO(data); r.url=request.url; r.request=request
        r.headers.update(headers)
        return r

def isolated(fn):
    s=requests.Session()
    s.trust_env=False; s.adapters.clear()
    s.mount("https://",Tap(fn))
    return s

def denied(*a,**kw):
    raise Refused("offline preparation; no HTTP")

FIXTURE_MANIFEST_SHA256="2140ac437c81dc0b538ea07706f06ac6faad7014b326f1b244b234c130998b11"

class Fixture:
    version=4
    kernel_id=24
    session=67
    def __init__(self,u,s=PLAN):
        self.u=u; self.s=s; self.code=200
        self.api=isolated(self.rpc)
        self.t=u.Transport(self.api)
        self.files={"metrics.json":encode({"status":"synthetic","examples":0}),
                    "adapter_config.json":encode({"peft_type":"LORA","fixture":True}),
                    "adapter_model.safetensors":b"FAKE-SYNTHETIC-BYTES-NOT-MODEL-WEIGHTS"}
        m={k:s[k] for k in ("run_id","base_model","data","code_sha","recipe_sha256","adapter_type")}
        m.update(schema_version=1, measurements={"status":"synthetic","cost_status":"unknown"},
                 files=[{"name":n,"size_bytes":len(v),"sha256":gitsha(v)} for n,v in self.files.items()])
        self.files["artifact_manifest.json"]=encode(m)
        self.wire=review_wire(u,self.t,s,SCRIPT)
        self.provider={
          "GetKernel":{"metadata":{"ref":s["ref"],"currentVersionNumber":self.version,"isPrivate":True},
                       "blob":{"slug":s["ref"],"source":SCRIPT.decode()}},
          "GetKernelSessionStatus":{"status":"COMPLETE"},
          "ListKernelSessionOutput":{"files":[{"fileName":n,"url":"https://storage.googleapis.com/fixture/"+n} for n in CAP]}}
        self.saved=encode({"ref":s["ref"],"versionNumber":self.version,"kernelId":self.kernel_id})
        self.witness={"evidence_kind":"synthetic","ref":s["ref"],"version":self.version,"kernel_id":self.kernel_id,
                      "session_id":self.session,"job_spec_sha256":gitsha(encode(s)),"wire_sha256":gitsha(self.wire),
                      "manifest_sha256":FIXTURE_MANIFEST_SHA256}
        self.download_headers={}
        self.http_code=200
    def close(self): self.api.close()
    def rpc(self,req):
        name=req.url.removeprefix(self.u.BASE)
        check(name in self.provider and req.method=="POST","not a fixture read")
        bound=self.u.immutable(self.s["ref"],self.version)
        if name=="ListKernelSessionOutput": bound["pageSize"]=5
        check(self.u.obj(req.body)==bound,"fixture will not service unbound/latest")
        return self.code,encode(self.provider[name]),{"Content-Type":"application/json"}
    def downloads(self):
        def get(req):
            check(req.method=="GET" and req.url.startswith("https://storage.googleapis.com/fixture/")
                  and "Authorization" not in req.headers and "Cookie" not in req.headers,"not a fixture GET")
            return self.http_code,self.files[req.url.rsplit("/",1)[-1]],self.download_headers
        return isolated(get)
    def collect(self,ledger,dest):
        return collect(self.u,self.t,ledger,self.s,self.wire,self.saved,self.witness,downloader(self.downloads),dest)

def demo(u,root,lose=False):
    check(root.exists() and root.is_dir() and not root.is_symlink() and not(root.stat().st_mode & 0o077),"private rehearsal root")
    f=Fixture(u)
    led=Ledger(root/"sim-intent.sqlite")
    calls=0
    try:
        with closing(sqlite3.connect(root/"sim-provider.sqlite",timeout=10)) as p:
            with p:
                p.execute("create table if not exists accepted(k integer primary key, wire text, response blob)")
            try:
                led.reserve(PLAN,f.wire)
            except Refused:
                led.verify(PLAN,f.wire)  # ambiguous intent is never repeated
            else:
                # This is the simulated network boundary; one accepted operation in a separate durable store.
                with p:
                    p.execute("insert into accepted values(1,?,?)",(gitsha(f.wire),f.saved))
                calls+=1
                if lose:
                    return {"state":"ambiguous_no_retry","evidence_kind":"synthetic","synthetic_submissions_this_call":calls,
                            "this_tool_remote_jobs":0,"provider_spend_observed_usd":None}
            row=p.execute("select wire,response from accepted where k=1").fetchone()
            if row is None or row[0]!=gitsha(f.wire):
                return {"state":"quarantine_no_confirmed_version","evidence_kind":"synthetic","synthetic_submissions_this_call":0,
                        "this_tool_remote_jobs":0,"provider_spend_observed_usd":None}
            f.saved=row[1]
            result=f.collect(led,root)
            return {"state":"rehearsal_complete","evidence_kind":"synthetic","receipt":result,
                    "synthetic_submissions_this_call":calls,"synthetic_total_accepted":p.execute("select count(*) from accepted").fetchone()[0],
                    "this_tool_remote_jobs":0,"cloud_admission":admission(PLAN)}
    finally:
        f.close()
