"""Independent offline cross-operator audit. Pass the three separately checked-out directories.
Never supplies a provider credential, real account name, real model or real service client."""
import argparse
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import sqlite3
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

def digest(b): return hashlib.sha256(b).hexdigest()
def enc(v): return json.dumps(v,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def failnet(event,args):
    if event in ("socket.connect","socket.getaddrinfo","socket.sendto"):
        raise AssertionError("network not permitted during audit")
def row(db, query):
    with contextlib.closing(sqlite3.connect(db)) as c:
        return c.execute(query).fetchone()

def synthetic(meta):
    # Invented, not a real checkpoint. Two formally valid one-rank synthetic tensors.
    entries = {}
    for i,side in enumerate(("A","B")):
        name="base_model.model.model.layers.0.self_attn.q_proj.lora_"+side+".weight"
        entries[name]={"dtype":"F32","shape":[1,1],"data_offsets":[4*i,4*(i+1)]}
    head=enc(entries); head+=b" "*(-len(head)%8)
    cfg={"base_model_name_or_path":meta["base_model"]["repo_id"],"revision":meta["base_model"]["revision"],
         "peft_type":"LORA","task_type":"CAUSAL_LM","inference_mode":True,"r":1,"bias":"none",
         "lora_alpha":2,"lora_dropout":0,"target_modules":["q_proj"]}
    data={"adapter_config.json":enc(cfg),"metrics.json":enc({"fixture_note":"never upload this canary"}),
          "adapter_model.safetensors":struct.pack("<Q",len(head))+head+struct.pack("<ff",0.0,0.0)}
    m=dict(schema_version=1,measurements={"status":"synthetic","cost_status":"not_measured"},
           files=[{"name":n,"size_bytes":len(b),"sha256":digest(b)} for n,b in sorted(data.items())],
           **{k:meta[k] for k in ("run_id","base_model","data","code_sha","recipe_sha256","adapter_type")})
    data["artifact_manifest.json"]=enc(m)
    return data

class Audit(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.root=Path(t.name)
    def ksetup(self):
        f=kr.Fixture(up); self.addCleanup(f.close)
        leg=k.Ledger(self.root/"k.sqlite"); leg.reserve(f.s,f.wire)
        return f,leg
    def output(self,fn,args):
        out=io.StringIO()
        with contextlib.redirect_stdout(out),contextlib.redirect_stderr(out):
            code=fn(args)
        return code,json.loads(out.getvalue())
    def test_kaggle_no_submit_no_session_no_charge_quote(self):
        code,v=self.output(k.main,["submit"])
        self.assertEqual((code,v["state"],v["live_send_enabled"],v["this_tool_remote_jobs"]),(2,"NO_SUBMIT",False,0))
        self.assertIsNone(v["session_binding"]); self.assertIsNone(v["confirmed_charge_upper_bound_usd"])
        self.assertIsNone(v["verified_effective_timeout_seconds"])
    def test_kaggle_one_attempt_recovery_then_reverification(self):
        out=[kr.demo(up,self.root,lose) for lose in (True,False,False)]
        self.assertEqual([r["synthetic_submissions_this_call"] for r in out],[1,0,0])
        self.assertEqual(out[-1]["synthetic_total_accepted"],1)
        self.assertEqual(out[-1]["receipt"],out[-2]["receipt"])
        self.assertEqual(out[-1]["receipt"]["state"],"synthetic_result_verified")
    def test_kaggle_public_or_missing_session_never_publishes_result(self):
        f,leg=self.ksetup()
        for obj,key,value in [(f.witness,"session_id",None),(f.provider["GetKernel"]["metadata"],"isPrivate",False),
                              (f.witness,"job_spec_sha256","a"*64),(f.witness,"manifest_sha256","b"*64)]:
            with self.subTest(key=key),patch.dict(obj,{key:value}),self.assertRaises((k.Refused,up.Stop)):
                f.collect(leg,self.root)
            self.assertEqual(list(self.root.glob("?"*64)),[])
    def test_kaggle_verified_bytes_to_hf_offline_projection(self):
        f,leg=self.ksetup()
        data=synthetic(f.s); pin=digest(data["artifact_manifest.json"])
        f.files=data; f.witness["manifest_sha256"]=pin
        r=f.collect(leg,self.root)
        self.assertEqual(r["result_sha256"],pin)
        self.check_projection(self.root/pin,pin)
        name="adapter_model.safetensors"; data[name]=data[name][:-1]
        with self.assertRaises(k.Refused):f.collect(leg,self.root)
        self.check_projection(self.root/pin,pin) # prior good bundle untouched
    def check_projection(self,path,pin):
        stored=a.prepare(path,pin)
        self.assertEqual(set(stored),set(s.PATHS))
        self.assertNotIn(b"never upload this canary",b"".join(stored.values()))
        self.assertEqual(json.loads(stored[a.PROVENANCE])["input_manifest_sha256"],pin)
        with self.assertRaises(a.Blocked):a.prepare(path,pin,verified_run_required=True)
    def test_modal_no_submit_unknown_credit(self):
        c,r=self.output(m.main,["live"]);self.assertEqual((c,r["state"]),(2,"NO_SUBMIT"))
        for k0 in ["account_credit_remaining","account_net_spend_cap","remote_job_id","actual_cost"]:
            self.assertIsNone(r[k0])
    def test_modal_unverified_privacy_report(self):
        c,r=self.output(m.main,["live"]);self.assertEqual(c,2)
        self.assertIsNone(r["private"],"unobserved target cannot be reported private")
    def test_modal_ambiguous_id_deadline(self):
        state=self.root/"state"
        self.assertEqual(m.process(state,"lost-ack",100,"lost"),"UNCERTAIN")
        self.assertEqual(m.process(state,"lost-ack",100+m.DEADLINE),"EXPIRED")
        self.assertEqual(m.process(state,"lost-ack",200+m.DEADLINE),"EXPIRED")
        self.assertEqual(row(state/"synthetic.sqlite","select count(*),sum(cancelled) from jobs"),(1,1))
        self.assertFalse((state/"result-lost-ack").exists())
    def test_modal_without_job_id_no_retry_or_cancel(self):
        state=self.root/"state"
        self.assertEqual(m.process(state,"unbound",100,"pre"),"UNCERTAIN")
        self.assertEqual(m.process(state,"unbound",10000,cancel=True),"UNCERTAIN")
        self.assertEqual(row(state/"synthetic.sqlite","select count(*) from jobs")[0],0)
    def test_modal_fault_atomic_then_resume(self):
        state=self.root/"state";target=state/"result-durable"
        self.assertEqual(m.process(state,"durable",11),"SUBMITTED")
        with self.assertRaises(m.Refused):m.process(state,"durable",12,"tamper")
        self.assertFalse(target.exists());self.assertFalse(list(state.glob(".download-*")))
        self.assertEqual(m.process(state,"durable",13),"RECEIVED")
        self.assertEqual(m.process(state,"durable",14),"RECEIVED")
        self.assertEqual(row(state/"synthetic.sqlite","select count(*) from jobs")[0],1)
    def test_modal_verified_bytes_to_hf_offline_projection(self):
        req=m.request("audit-pair");cid="fc-2026";data=synthetic(req)
        pin=digest(data["artifact_manifest.json"])
        proof={"provider":"modal","mode":"synthetic","private":True,"intent_id":req["run_id"],
               "job_spec_sha256":digest(enc(req)),"remote_job_id":cid,"remote_session_id":None,
               "state":"RECEIVED","result_sha256":pin,"actual_cost":None}
        for k0,v in [("private",False),("remote_job_id","fc-other"),("intent_id","another"),("result_sha256","9"*64)]:
            with self.subTest(key=k0),patch.dict(proof,{k0:v}),self.assertRaises(m.Refused):
                m.inspect_files(lambda n:[data[n]],req,proof,cid)
        m.inspect_files(lambda n:[data[n]],req,proof,cid,self.root)
        self.check_projection(self.root,pin)
    def hfsetup(self):
        path=self.root/"bundle";path.mkdir()
        data=synthetic(m.request("hf-private"));pin=digest(data["artifact_manifest.json"])
        for n,b in data.items():(path/n).write_bytes(b)
        self.hub=hf.MemoryHub()
        def call(change=None):
            @contextlib.contextmanager
            def authority(*args):
                g=hf.grant(*args)
                if change: g.update(change)
                yield g
            return s.stage(path,pin,repo=hf.REPO,parent=hf.PARENT,authority=authority,hub=self.hub,clock=lambda:hf.NOW)
        return call,path,pin
    def test_hf_no_live_publish_and_no_manual_grants(self):
        call,path,pin=self.hfsetup()
        code,r=self.output(s.main,["publish","--bundle",str(path),"--manifest-sha256",pin])
        self.assertEqual(code,2);self.assertFalse(r["live_write"])
        for key,value in [("reserved_free_bytes",None),("remaining_private_bytes",None),("hard_zero_cost",None),
                          ("expected_parent","0"*40),("expires_at",hf.NOW),("visibility_locked",None)]:
            with self.subTest(key=key),self.assertRaises(a.Blocked):call({key:value})
        self.hub.private=False
        with self.assertRaises(a.Blocked):call()
        self.assertEqual(self.hub.writes,0)
    def test_hf_known_committed_receipt_reconciliation(self):
        call,_,_=self.hfsetup();self.hub.lose=True
        with self.assertRaises(a.Blocked):call()
        r=call(); self.assertEqual(r["revision"],self.hub.head); self.assertEqual(self.hub.writes,1)
    def test_hf_no_second_transfer_after_ambiguous_ack_without_visible_version(self):
        call,_,_=self.hfsetup()
        attempts=[]
        def uncertain(*args):
            attempts.append(1)
            raise TimeoutError("synthetic ambiguous reply, no visible version")
        with patch.object(self.hub,"commit",side_effect=uncertain):
            for _ in range(2):
                with self.assertRaises(a.Blocked): call()
        self.assertEqual(len(attempts),1,"a missing version is not evidence of no write attempt")

    def shared_lora_fixture(self, v2):
        # Reconstruct the original author's fixture in memory, checking its previously observed bytes.
        cfg={"base_model_name_or_path":"Qwen/Qwen2.5-0.5B-Instruct","bias":"none","inference_mode":True,
             "lora_alpha":16,"lora_dropout":0.0,"peft_type":"LORA","r":8,
             "revision":"7ae557604adf67be50417f59c2c2f167def9a775","target_modules":["q_proj","v_proj"],"task_type":"CAUSAL_LM"}
        entries=[(target,side) for target in (("q_proj","v_proj") if v2 else ("q_proj",)) for side in ("A","B")]
        head=enc({f"base_model.model.model.layers.0.self_attn.{target}.lora_{side}.weight":
            {"data_offsets":[i*256,(i+1)*256],"dtype":"F32","shape":[8,8]} for i,(target,side) in enumerate(entries)})
        head+=b" "*(-len(head)%8)
        data={"adapter_config.json":enc(cfg)+b"\n","adapter_model.safetensors":struct.pack("<Q",len(head))+head+bytes(256*len(entries)),
              "metrics.json":enc({"synthetic_transport_fixture":True,"training_was_not_run":True})+b"\n"}
        meta={"adapter_type":"qlora","base_model":{"repo_id":cfg["base_model_name_or_path"],"revision":cfg["revision"]},
              "code_sha":"b"*40,"data":{"train_sha256":"c"*64,"validation_sha256":"d"*64},"run_id":"lora-"+"a"*24,
              "recipe_sha256":"a"*64,"schema_version":1,"measurements":{"cost_status":"provider_unverified","status":"verified_local_run"},
              "files":[{"name":n,"size_bytes":len(b),"sha256":digest(b)} for n,b in sorted(data.items())]}
        if v2:meta["measurements"]={"cost_status":"not_measured","status":"synthetic_fixture"}
        raw=enc(meta)+b"\n"; pin=digest(raw)
        self.assertEqual(pin,"3398b9e8b30c5783c6dd2eb6928bebade2b302cb36682479b58d560b3150acde" if v2 else "bc0eb1250fdaefd8e62c578ba1f53f02a8af9b28ebe610d8d36ed80137ec4a05")
        req=dict(kr.PLAN,**{x:meta[x] for x in ("base_model","data","run_id","code_sha","recipe_sha256","adapter_type")})
        self.assertEqual(set(k.manifest(up,raw,req)),set(data))
        data["artifact_manifest.json"]=raw
        for n,b in data.items():(self.root/n).write_bytes(b)
        with self.assertRaises(a.Blocked):a.prepare(self.root,pin,verified_run_required=True)
        if v2:
            self.assertEqual(set(a.prepare(self.root,pin)),set(s.PATHS))
            self.assertEqual(set(m.validate_manifest(meta,req)),set(a.CAPS)-{a.MANIFEST})
        else:
            with self.assertRaises(a.Blocked):a.prepare(self.root,pin)
            with self.assertRaises(m.Refused):m.validate_manifest(meta,req)
    def test_shared_lora_contract_fixture_1(self): self.shared_lora_fixture(False)
    def test_shared_lora_contract_fixture_2(self): self.shared_lora_fixture(True)
    def test_hf_explicit_no_training_cannot_pass_verified_run_validation(self):
        req=m.request("lora-"+"a"*24); data=synthetic(req)
        meta=json.loads(data["artifact_manifest.json"])
        meta["measurements"]={"cost_status":"provider_unverified","status":"verified_local_run"}
        data["metrics.json"]=enc({"synthetic_transport_fixture":True,"training_was_not_run":True})+b"\n"
        for descriptor in meta["files"]:
            if descriptor["name"]=="metrics.json":
                b=data["metrics.json"]; descriptor.update(sha256=digest(b),size_bytes=len(b))
        raw=enc(meta);data["artifact_manifest.json"]=raw
        for n,b in data.items():(self.root/n).write_bytes(b)
        with self.assertRaises(a.Blocked):a.prepare(self.root,digest(raw),verified_run_required=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--kaggle",type=Path,required=True);p.add_argument("--modal",type=Path,required=True)
    p.add_argument("--hf",type=Path,required=True);p.add_argument("--source235",type=Path,required=True)
    args=p.parse_args();sys.addaudithook(failnet)
    sys.path[:0]=[str(x.resolve()) for x in (args.kaggle,args.modal,args.hf)]
    import training_kaggle as k, rehearsal as kr, operator_modal as m
    import artifact as a,storage as s,test_storage as hf
    up=k.source235(args.source235)
    unittest.main(argv=[sys.argv[0],"-v"])
