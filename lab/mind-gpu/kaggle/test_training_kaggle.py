"""Offline regression suite; authenticated SDK reads stop inside an HTTP adapter."""
import contextlib
import copy
import io
import json
import os
from pathlib import Path
import socket
import tempfile
from concurrent.futures import ThreadPoolExecutor
import unittest
from unittest.mock import patch

import training_kaggle as k
from rehearsal import Fixture, PLAN, SCRIPT, demo

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.u=k.source235(os.environ.get("AIW_235_SOURCE"))
    def setUp(self):
        self.guard=patch.object(socket.socket,"connect",side_effect=AssertionError("network forbidden"))
        self.guard.start(); self.addCleanup(self.guard.stop)
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name); self.f=Fixture(self.u); self.addCleanup(self.f.close)
        self.led=k.Ledger(self.root/"ledger")
        self.led.reserve(PLAN,self.f.wire)
    def read(self):
        return self.f.collect(self.led,self.root)
    def rejected(self):
        return self.assertRaises((k.Refused,self.u.Stop))
    def test_default_plan_and_submit_are_no_submit(self):
        for action in ("plan","submit"):
            out=io.StringIO()
            with contextlib.redirect_stdout(out): self.assertEqual(k.main([action]),2)
            r=json.loads(out.getvalue())
            self.assertFalse(r["live_send_enabled"])
            self.assertEqual(r["approved_spend_usd"],0)
            self.assertIsNone(r["confirmed_charge_upper_bound_usd"])
            self.assertIsNone(r["provider_spend_observed_usd"])
    def test_plan_entrypoint_accepts_audited_source(self):
        p=self.root/"p"; p.write_bytes(k.encode(PLAN))
        r=self.root/"r"; r.write_bytes(SCRIPT)
        args=["plan","--spec",str(p),"--runner",str(r)]
        if os.environ.get("AIW_235_SOURCE"): args+=["--upstream",os.environ["AIW_235_SOURCE"]]
        out=io.StringIO()
        with contextlib.redirect_stdout(out): self.assertEqual(k.main(args),2)
        self.assertEqual(json.loads(out.getvalue())["wire_sha256"],k.gitsha(self.f.wire))
    def test_real_sdk_encoded_dataset_and_private_limit(self):
        d=self.u.obj(self.f.wire)
        self.assertEqual(d["datasetDataSources"],[PLAN["data_attachment"]])
        self.assertEqual(d["modelDataSources"],[PLAN["model_attachment"]])
        self.assertEqual(d["text"].encode(),SCRIPT); self.assertTrue(d["isPrivate"])
        self.assertFalse(d["enableInternet"]); self.assertEqual(d["sessionTimeoutSeconds"],600)
        self.assertFalse(self.f.api.get_adapter("https://").calls)
    def test_requested_cost_is_not_quote(self):
        r=k.admission(PLAN)
        self.assertEqual(r["requested_max_device_seconds"],1200)
        for key in ("remaining_free_seconds","verified_effective_timeout_seconds","confirmed_device_count","confirmed_charge_upper_bound_usd"):
            self.assertIsNone(r[key])
    def test_altered_upstream_never_executes(self):
        p=self.root/"up"; p.write_bytes(b"raise AssertionError('executed')")
        with self.rejected(): k.source235(p)
    def test_spec_negative_controls(self):
        for key,v in [("run_id","../x"),("code_sha","main"),("recipe_sha256","3"),("devices",True),
                      ("timeout_seconds",1801),("timeout_seconds",True),("data_attachment","x"),
                      ("model_attachment","owner/base/transformers/unpinned"),("adapter_type","lora;"),
                      ("base_model",{"repo_id":"y/..","revision":"1"*40}),
                      ("data",{"train_sha256":"2"*64,"validation_sha256":"2"*64}),("owner_approved",True)]:
            with self.subTest(key=key),self.rejected(): k.spec(dict(PLAN,**{key:v}))
    def test_wire_bound_to_exact_script(self):
        with self.rejected(): k.review_wire(self.u,self.f.t,PLAN,SCRIPT+b"#")
    def test_once_even_if_plan_changed(self):
        for plan,wire in [(PLAN,self.f.wire),(dict(PLAN,run_id="other"),self.f.wire),(PLAN,self.f.wire+b" ")]:
            with self.rejected(): self.led.reserve(plan,wire)
        with self.rejected(): self.led.verify(dict(PLAN,run_id="other"),self.f.wire)
        with self.rejected(): self.led.verify(PLAN,self.f.wire+b" ")
    def test_concurrent_reservations(self):
        def attempt(_):
            try:
                k.Ledger(self.root/"second").reserve(PLAN,self.f.wire); return 1
            except k.Refused: return 0
        with ThreadPoolExecutor(8) as pool: self.assertEqual(sum(pool.map(attempt,range(24))),1)
    def test_lost_response_reopen_and_replay(self):
        self.assertEqual(demo(self.u,self.root,True)["state"],"ambiguous_no_retry")
        r=demo(self.u,self.root)
        self.assertEqual(r["synthetic_submissions_this_call"],0)
        self.assertEqual(r["synthetic_total_accepted"],1)
        self.assertEqual(r["receipt"],demo(self.u,self.root)["receipt"])
        self.assertIsNone(r["receipt"]["actual_cost"])
    def test_crash_before_send_does_not_guess_or_retry(self):
        k.Ledger(self.root/"sim-intent.sqlite").reserve(PLAN,self.f.wire)
        x=demo(self.u,self.root)
        self.assertEqual(x["state"],"quarantine_no_confirmed_version")
        self.assertEqual(x["synthetic_submissions_this_call"],0)
    def test_ambiguous_save(self):
        for reply in (None,b"{}",self.f.saved.replace(b"24",b"true"),b'{"code":7,"ref":"synthetic/ai-world-training","versionNumber":4,"kernelId":24}'):
            with self.rejected(): k.ticket(self.u,self.led,PLAN,self.f.wire,reply)
    def test_no_fake_244_permission(self):
        with self.rejected(): k.ticket(self.u,self.led,PLAN,self.f.wire,b'{"ref":"synthetic/ai-world-244","versionNumber":4,"kernelId":24}')
    def test_witness_bindings(self):
        for key,v in [("evidence_kind","live"),("wire_sha256","a"*64),("job_spec_sha256","a"*64),
                      ("version",1),("version",True),("ref","synthetic/foreign"),("kernel_id",42),
                      ("session_id",True),("session_id",None),("manifest_sha256","0"*60)]:
            with self.subTest(key=key),patch.dict(self.f.witness,{key:v}),self.rejected(): self.read()
    def test_rpc_identity_and_status(self):
        meta=self.f.provider["GetKernel"]["metadata"]
        for key,v in [("isPrivate",False),("currentVersionNumber",5),("ref","synthetic/foreign")]:
            with patch.dict(meta,{key:v}),self.rejected(): self.read()
        for status in ("RUNNING","ERROR","NEW_SCRIPT","unavailable"):
            with patch.dict(self.f.provider["GetKernelSessionStatus"],status=status),self.rejected(): self.read()
    def test_sdk_read_failures_never_submit(self):
        for code in (301,403,404,429,503):
            self.f.code=code
            with self.rejected(): self.read()
        self.assertTrue(all(r.url.endswith(("GetKernel","GetKernelSessionStatus","ListKernelSessionOutput")) for r,_ in self.f.api.get_adapter("https://").calls))
    def test_output_success_does_not_evaluate_or_publish(self):
        r=self.read()
        d=self.root/r["result_sha256"]
        self.assertEqual({f.name for f in d.iterdir()},set(k.CAP))
        self.assertEqual(r["state"],"synthetic_result_verified")
        self.assertIs(r["private"],True)
        self.assertIsNone(r["actual_cost"])
        self.assertIn("FAKE", (d/"adapter_model.safetensors").read_text())
    def test_wrong_file_list(self):
        files=self.f.provider["ListKernelSessionOutput"]
        old=files["files"]
        for ls in (old[:-1],old+[old[0]],old[:-1]+[old[1]],old[:-1]+[dict(old[-1],fileName="../config")]):
            with patch.dict(files,files=ls),self.rejected(): self.read()
        with patch.dict(files,nextPageToken="more"),self.rejected(): self.read()
    def test_bad_urls(self):
        rr=self.f.provider["ListKernelSessionOutput"]["files"][0]
        for url in ("http://storage.googleapis.com/f","https://user@storage.googleapis.com/f","https://other.org/f","https://storage.googleapis.com/f#x","https://storage.googleapis.com/f\nx"):
            with patch.dict(rr,url=url),self.rejected(): self.read()
    def test_bounded_redirect_and_bad_length(self):
        for code in (302,404):
            self.f.http_code=code
            with self.rejected(): self.read()
        self.f.http_code=200
        for h in ({"Content-Encoding":"gzip"},{"Content-Length":"-3"},{"Content-Length":"16385"},{"Content-Length":"1"}):
            with patch.dict(self.f.download_headers,h),self.rejected(): self.read()
    def test_tampered_and_oversize_never_promoted(self):
        for data in (b"other",b"x"*65537,b""):
            with patch.dict(self.f.files,{"adapter_config.json":data}),self.rejected(): self.read()
            self.assertFalse((self.root/self.f.witness["manifest_sha256"]).exists())
    def test_manifest_semantics_not_just_hash(self):
        m=self.u.obj(self.f.files["artifact_manifest.json"])
        for key,v in [("schema_version",True),("run_id","other"),("base_model",PLAN["base_model"]|{"revision":"9"*40}),
                      ("data",PLAN["data"]|{"validation_sha256":"9"*64}),("code_sha","9"*40),
                      ("recipe_sha256","9"*64),("adapter_type","qlora"),("measurements",{}),
                      ("files",m["files"][:-1]*2),("files",[m["files"][0]]*3)]:
            raw=k.encode(dict(m,**{key:v}))
            with patch.dict(self.f.files,{"artifact_manifest.json":raw}),patch.dict(self.f.witness,manifest_sha256=k.gitsha(raw)),self.rejected():
                self.read()
    def test_file_descriptor_constraints(self):
        m=self.u.obj(self.f.files["artifact_manifest.json"])
        for k1,v in [("size_bytes",True),("size_bytes",0),("size_bytes",2**35),("size_bytes",1),("sha256","0"*64),("name","optimizer.pt")]:
            bad=copy.deepcopy(m); bad["files"][0][k1]=v; raw=k.encode(bad)
            with patch.dict(self.f.files,{"artifact_manifest.json":raw}),patch.dict(self.f.witness,manifest_sha256=k.gitsha(raw)),self.rejected():
                self.read()
    def test_no_signed_url_disclosed_in_receipt(self):
        self.assertNotIn("https:",k.encode(self.read()).decode())
    def test_concurrent_readers_publish_identical_result(self):
        def worker(_):
            f=Fixture(self.u)
            try: return f.collect(self.led,self.root)["result_sha256"]
            finally: f.close()
        with ThreadPoolExecutor(6) as pool: hashes=set(pool.map(worker,range(12)))
        self.assertEqual(hashes,{self.f.witness["manifest_sha256"]})
        self.assertEqual(len(list((self.root/next(iter(hashes))).iterdir())),4)
    def test_worker_cannot_self_attest_an_altered_manifest(self):
        m=self.u.obj(self.f.files["artifact_manifest.json"])
        m["measurements"]["status"]="great"
        self.f.files["artifact_manifest.json"]=k.encode(m)
        with self.rejected(): self.read()
    def test_disk_cache_revalidated(self):
        result=self.read()
        (self.root/result["result_sha256"]/"metrics.json").write_bytes(b"old")
        with self.rejected(): self.read()
    def test_symlink_cache_refused(self):
        d=self.root/self.f.witness["manifest_sha256"]; d.symlink_to(self.root,target_is_directory=True)
        with self.rejected(): self.read()
    def test_open_dir_refused(self):
        self.root.chmod(0o755)
        with self.rejected(): self.read()
    def test_all_mutations_forbidden(self):
        for name in ("SaveKernel","CancelKernelSession","DeleteKernel","CreateKernelSession"):
            with self.rejected(): self.f.t.call("kernels.KernelsApiService",name,None,None)
    def test_interrupted_publish_can_retry(self):
        with patch("os.rename",side_effect=OSError("simulated disk failure")), self.assertRaises(OSError): self.read()
        self.assertFalse((self.root/self.f.witness["manifest_sha256"]).exists())
        self.assertEqual(self.read()["state"],"synthetic_result_verified")

if __name__=="__main__": unittest.main()
