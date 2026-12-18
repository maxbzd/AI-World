import contextlib
import copy
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import operator_modal as op
from fixture_modal import bundle


class OperatorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)/"job"
        self.req = op.request("smoke")
        self.cid = "fc-synthetic"
        self.files, self.proof = bundle(self.req, self.cid)

    def step(self, now=10, fault=None, cancel=False):
        return op.process(self.root, "smoke", now, fault, cancel)

    def calls(self):
        with contextlib.closing(sqlite3.connect(self.root/"synthetic.sqlite")) as d:
            return d.execute("select count(*),coalesce(sum(cancelled),0) from jobs").fetchone()

    def get(self, args):
        return subprocess.run([sys.executable,"-B",str(Path(__file__).with_name("operator_modal.py")),*map(str,args)],
                              check=False, capture_output=True, text=True, timeout=10)

    def test_entry_point_private_and_repeat(self):
        args = ["step",self.root,"smoke","--now"]
        self.assertEqual(json.loads(self.get([*args,0]).stdout)["state"],"SUBMITTED")
        self.assertEqual(json.loads(self.get([*args,1]).stdout)["state"],"RECEIVED")
        self.assertEqual(json.loads(self.get([*args,2]).stdout)["state"],"RECEIVED")
        p = self.get(["receipt",self.root,"smoke"])
        self.assertEqual(p.returncode,0,p.stdout)
        proof = json.loads(p.stdout)
        self.assertEqual(proof["mode"], "synthetic")
        self.assertIs(proof["private"], True)
        self.assertIsNone(proof["actual_cost"])
        root = self.root/"result-smoke"
        self.assertEqual(sorted(x.name for x in root.iterdir()), sorted([op.META,*op.CAPS]))
        manifest = (root/op.META).read_bytes()
        self.assertEqual(op.sha(manifest),proof["result_sha256"])
        self.assertEqual(op.decode(manifest)["measurements"],{"status":"synthetic_fixture","cost_status":"not_measured"})
        self.assertEqual(self.calls(),(1,0))

    def test_cli_live_never_probes_auth_sdk_network_or_disk(self):
        with patch.object(op,"private_root",side_effect=AssertionError), patch("socket.socket",side_effect=AssertionError):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(op.main(["live"]),2)
            blocked = json.loads(out.getvalue())
            self.assertEqual(blocked["state"],"NO_SUBMIT")
            self.assertIsNone(blocked["private"])
            self.assertIs(blocked["required_private"], True)
        self.assertFalse(self.root.exists())

    def test_forecast_never_is_credit_or_invoice(self):
        p = op.plan()
        D = op.Decimal
        expected = sum(D(x) for x in (".3708", ".04716", ".031968", ".18", ".04"))
        self.assertEqual(D(p["forecast_gross_usd"]["total"]),expected)
        self.assertEqual(expected,D(".669928"))
        for key in ("actual_cost","account_net_spend_cap","account_credit_expiry","account_credit_remaining"):
            self.assertIsNone(p[key])
        self.assertTrue(p["blockers"])

    def test_legacy_pending_and_cached_bundles_remain_readable(self):
        legacy_receipt = op.decode(bundle(self.req, self.cid, "synthetic")[0][op.META])
        self.assertEqual(legacy_receipt["measurements"]["status"],"synthetic")
        with patch("fixture_modal.SYNTHETIC_STATUS","synthetic"):
            self.assertEqual(self.step(),"SUBMITTED")
        self.assertEqual(self.step(11),"RECEIVED")
        actual = op.decode((self.root/"result-smoke"/op.META).read_bytes())
        self.assertEqual(actual["measurements"],legacy_receipt["measurements"])
        self.assertEqual(self.get(["receipt",self.root,"smoke"]).returncode,0)
        self.assertEqual(self.calls(),(1,0))

    def test_measurement_status_cannot_claim_live_verified_or_actual_spend(self):
        for measurement in ({"status":"verified", "cost_status":"not_measured"},
                            {"status":"live", "cost_status":"not_measured"},
                            {"status":"synthetic_fixture", "cost_status":"verified"},
                            {"status":"synthetic", "cost_status":"verified"},
                            {"status":"synthetic_fixture","cost_status":"not_measured","actual_cost":0},
                            {"status":["synthetic_fixture"], "cost_status":"not_measured"}):
            manifest = op.decode(self.files[op.META])
            manifest["measurements"] = measurement
            with self.subTest(measurement=measurement), self.assertRaisesRegex(op.Refused,"measured"):
                op.validate_manifest(manifest,self.req)

    @unittest.skipUnless(os.getenv("AW_MODAL_SHARED_FIXTURE_DIR"),"exact independent fixture not supplied")
    def test_exact_shared_lora_v2_fixture(self):
        folder = Path(os.environ["AW_MODAL_SHARED_FIXTURE_DIR"])
        self.assertEqual(set(p.name for p in folder.iterdir()),{op.META,*op.CAPS})
        run = "lora-" + "a"*24
        req = dict(op.request(run), adapter_type="qlora", code_sha="b"*40, recipe_sha256="a"*64,
                   base_model={"repo_id":"Qwen/Qwen2.5-0.5B-Instruct",
                               "revision":"7ae557604adf67be50417f59c2c2f167def9a775"},
                   data={"train_sha256":"c"*64,"validation_sha256":"d"*64})
        proof = dict(self.proof, intent_id=run, job_spec_sha256=op.sha(op.blob(req)),
                     result_sha256="3398b9e8b30c5783c6dd2eb6928bebade2b302cb36682479b58d560b3150acde")
        self.root.mkdir(mode=0o700)
        op.inspect_files(lambda name:op.local_chunks(folder/name),req,proof,self.cid,self.root)
        op.verify_cache(self.root,req,proof,self.cid)
        for n in {op.META,*op.CAPS}:
            self.assertEqual((self.root/n).read_bytes(),(folder/n).read_bytes())

    def test_loss_after_acceptance(self):
        self.assertEqual(self.step(fault="lost"),"UNCERTAIN")
        self.assertEqual(self.step(11),"RECEIVED")
        self.assertEqual(self.calls(),(1,0))

    def test_loss_before_acceptance_never_retries(self):
        self.assertEqual(self.step(fault="pre"),"UNCERTAIN")
        for t in [10,20,9999]:
            self.assertEqual(self.step(t),"UNCERTAIN")
        self.assertEqual(self.calls(),(0,0))

    def test_concurrent_entrypoint_issues_only_one_submit(self):
        cli = [sys.executable,"-B",str(Path(__file__).with_name("operator_modal.py")),"step",str(self.root),"smoke","--now","10"]
        procs = [subprocess.Popen(cli,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) for _ in range(6)]
        states = []
        for p in procs:
            out,err = p.communicate(timeout=15)
            self.assertEqual(p.returncode,0,(out,err))
            states.append(json.loads(out)["state"])
        self.assertEqual(states.count("SUBMITTED"),1)
        self.assertEqual(self.calls(),(1,0))

    def test_timeout_before_fetch_even_if_completed(self):
        self.step(0)
        self.assertEqual(self.step(1799,fault="hold"),"SUBMITTED")
        self.assertEqual(self.step(1800),"EXPIRED")
        self.assertEqual(self.step(1801),"EXPIRED")
        self.assertEqual(self.calls(),(1,1))
        self.assertFalse((self.root/"result-smoke").exists())

    def test_late_download_never_counts_as_success(self):
        self.step(0)
        with patch.object(op.time,"monotonic",side_effect=[0,0,2]):
            self.assertEqual(self.step(1799),"EXPIRED")
        self.assertEqual(self.calls(),(1,1))
        self.assertFalse((self.root/"result-smoke").exists())

    def test_cancel_ambiguous_ack_by_verified_id(self):
        self.step(0,"lost")
        self.assertEqual(self.step(8,cancel=True),"CANCEL_REQUESTED")
        self.assertEqual(self.step(8,cancel=True),"CANCEL_REQUESTED")
        self.assertEqual(self.calls(),(1,1))

    def test_clock_rewind(self):
        self.step(); self.step(20,"hold")
        with self.assertRaises(op.Refused):
            self.step(19)
        self.assertEqual(self.calls(),(1,0))

    def test_modified_download_not_published_then_repair_without_resubmit(self):
        self.step()
        with self.assertRaises(op.Refused): self.step(11,"tamper")
        self.assertFalse((self.root/"result-smoke").exists())
        self.assertEqual(self.step(12),"RECEIVED")
        self.assertEqual(self.calls(),(1,0))

    def test_corrupt_cache_refuses_receipt(self):
        self.step(); self.step()
        (self.root/"result-smoke"/"metrics.json").write_bytes(b"{}")
        self.assertEqual(self.get(["receipt",self.root,"smoke"]).returncode,2)
        with self.assertRaises(op.Refused): self.step(11)

    def test_unknown_run_does_not_leak_receipt(self):
        self.step(); self.step()
        self.assertEqual(self.get(["receipt",self.root,"other"]).returncode,2)

    def test_private_directory_required(self):
        self.root.mkdir(mode=0o755); self.root.chmod(0o755)
        with self.assertRaises(op.Refused): self.step()

    def test_no_symlinks(self):
        self.root.symlink_to(Path(self.tmp.name))
        with self.assertRaises(op.Refused): self.step()

    def test_no_traversal(self):
        for s in ["../x","a/b","..","a x","a"*65]:
            with self.subTest(s=s), self.assertRaises(op.Refused): op.process(self.root,s,0)
        self.assertFalse(self.root.exists())

    def test_mismatched_receipts_before_read(self):
        for k,v in {"remote_job_id":"fc-other","private":1,"mode":"live","state":"SUBMITTED",
                    "actual_cost":0,"job_spec_sha256":"0"*64,"result_sha256":"xxx","provider":"kaggle",
                    "remote_session_id":"x","intent_id":"other"}.items():
            p = dict(self.proof); p[k]=v
            with self.subTest(k=k), self.assertRaises(op.Refused):
                op.inspect_files(lambda n:self.fail("should not read remote"), self.req,p,self.cid)

    def test_independent_manifest_digest(self):
        files = dict(self.files)
        m = op.decode(files[op.META]); files["metrics.json"]=b"{}"
        metric = next(x for x in m["files"] if x["name"] == "metrics.json")
        metric.update(size_bytes=2,sha256=op.sha(b"{}"))
        files[op.META]=op.blob(m)
        with self.assertRaisesRegex(op.Refused,"manifest not attested"):
            op.inspect_files(lambda n:[files[n]],self.req,self.proof,self.cid)

    def test_manifest_source_binding(self):
        for key,val in [("run_id","other"),("code_sha","9"*40),("schema_version",True),
                        ("base_model",{}),("data",{}),("recipe_sha256","0"*64),
                        ("adapter_type","qlora"),("measurements",{"status":"real"})]:
            m = op.decode(self.files[op.META]); m[key]=val
            with self.subTest(k=key), self.assertRaises(op.Refused): op.validate_manifest(m,self.req)

    def test_invalid_artifact_rows(self):
        m = op.decode(self.files[op.META])
        for key,v in [("name","../escape"),("name","optimizer.pt"),("size_bytes",True),("size_bytes",0),
                      ("size_bytes",1<<30),("sha256","0")]:
            b = copy.deepcopy(m); b["files"][0][key]=v
            with self.subTest(k=key,v=v), self.assertRaises(op.Refused): op.validate_manifest(b,self.req)
        for rows in [[],m["files"][:-1], [m["files"][0]]*3]:
            with self.assertRaises(op.Refused): op.validate_manifest(dict(m,files=rows),self.req)

    def test_bounded_bytes_only(self):
        for chunks in [[b"12345"],[b"12",b"345"],[b""],["url"],[]]:
            with self.subTest(c=chunks), self.assertRaises(op.Refused): op.copy_chunks(chunks,io.BytesIO(),4)

    def test_wire_uses_only_bound_sdk_methods(self):
        from unittest.mock import MagicMock
        fn, vol, lookup = MagicMock(),MagicMock(),MagicMock()
        fn.spawn.return_value.object_id=self.cid
        w = op.BoundCalls(fn, vol, lookup)
        self.assertEqual(w.submit_once(self.req),self.cid)
        fn.spawn.assert_called_once_with(self.req)
        w.chunks("smoke",self.cid,op.META)
        vol.read_file.assert_called_once_with("runs/smoke/"+self.cid+"/"+op.META)
        w.cancel(self.cid)
        lookup.assert_called_once_with(self.cid)
        lookup.return_value.cancel.assert_called_once_with(terminate_containers=False)
        self.assertFalse(fn.spawn.return_value.get.called)

    def test_ambiguous_ids_do_not_escape(self):
        for x in ["fc-/foo","fc-","https://x","fc-x/../f"]:
            with self.subTest(x=x),self.assertRaises(op.Refused):
                op.BoundCalls(None,None,None).chunks("smoke",x,op.META)

    def test_json_parser_rejects_duplicate_and_nonfinite(self):
        for data in [b'{"x":1,"x":2}',b'{"n":NaN}']:
            with self.assertRaises(op.Refused): op.decode(data)


if __name__ == "__main__":
    unittest.main()
