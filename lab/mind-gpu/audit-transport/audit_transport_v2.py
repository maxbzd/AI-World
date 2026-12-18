"""Offline acceptance across the exact corrected Modal/HF snapshots and unchanged Kaggle operator."""
import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import audit as base


class Final(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name)
    def sample(self):
        fixture=self.root/"source";fixture.mkdir();x=base.Audit();x.root=fixture
        x.shared_lora_fixture(True)  # reconstruct exact original; mandatory fixed SHA assertion
        data={p.name:p.read_bytes() for p in fixture.iterdir()}
        meta=json.loads(data[a.MANIFEST]);keys=("run_id","adapter_type","code_sha","recipe_sha256","data","base_model")
        return data, {n:meta[n] for n in keys},base.digest(data[a.MANIFEST])
    def test_identical_artifact_bytes_both_transports_then_hf_offline(self):
        files,common,pin=self.sample()
        plan=dict(kr.PLAN,**common);f=kr.Fixture(up,plan);self.addCleanup(f.close)
        f.files=dict(files);f.witness["manifest_sha256"]=pin
        leg=k.Ledger(self.root/"k.sqlite");leg.reserve(plan,f.wire)
        dest=self.root/"kaggle-out";dest.mkdir(mode=0o700)
        r=f.collect(leg,dest);self.assertEqual(r["result_sha256"],pin)
        plan=dict(m.request(common["run_id"]),**common);cid="fc-testQ"
        proof={"provider":"modal","mode":"synthetic","private":True,"intent_id":plan["run_id"],
               "job_spec_sha256":base.digest(base.enc(plan)),"remote_job_id":cid,"remote_session_id":None,
               "state":"RECEIVED","result_sha256":pin,"actual_cost":None}
        dest2=self.root/"modal-out";dest2.mkdir(mode=0o700)
        m.inspect_files(lambda n:[files[n]],plan,proof,cid,dest2)
        outputs=[]
        for d in (dest/pin,dest2):
            self.assertEqual({p.name:p.read_bytes() for p in d.iterdir()},files)
            outputs.append(a.prepare(d,pin))
            with self.assertRaises(a.Blocked):a.prepare(d,pin,verified_run_required=True)
        self.assertEqual(outputs[0],outputs[1]);self.assertEqual(set(outputs[0]),set(s.PATHS))
        self.assertNotIn(a.METRICS,outputs[0]); self.assertNotIn(a.MANIFEST,outputs[0])
    def test_modal_unknown_privacy_in_plan_and_live(self):
        for cmd,code in [("plan",0),("live",2)]:
            out=io.StringIO()
            with contextlib.redirect_stdout(out):self.assertEqual(m.main([cmd]),code)
            v=json.loads(out.getvalue());self.assertEqual(v["state"],"NO_SUBMIT")
            self.assertIsNone(v["private"]);self.assertIs(v["required_private"],True)
            self.assertIsNone(v["account_net_spend_cap"]);self.assertIsNone(v["account_credit_remaining"])
            self.assertIsNone(v["actual_cost"])
    def test_neither_actual_output_claim_nor_live_receipt_admitted_to_modal_fixture(self):
        files,common,pin=self.sample();req=dict(m.request(common["run_id"]),**common)
        for status,cost in [("verified_local_run","provider_unverified"),("live","not_measured"),("synthetic_fixture","verified")]:
            v=json.loads(files[a.MANIFEST]);v["measurements"]={"status":status,"cost_status":cost}
            with self.assertRaises(m.Refused):m.validate_manifest(v,req)
        proof={"provider":"modal","mode":"live","private":True,"intent_id":req["run_id"],
               "job_spec_sha256":m.sha(m.blob(req)),"remote_job_id":"fc-test","remote_session_id":None,
               "state":"RECEIVED","result_sha256":pin,"actual_cost":None}
        with self.assertRaises(m.Refused):m.checked_receipt(proof,req,"fc-test")
    def test_old_uncertain_receipt_migrates_using_exact_legacy_bytes(self):
        d=self.root/"repo";intent="original"
        def cli(where,commands):
            prog="import sys,runpy;sys.path[:0]=[sys.argv.pop(1),sys.argv.pop(1)];from audit import failnet;sys.addaudithook(failnet);runpy.run_module('operator_modal',run_name='__main__',alter_sys=True)"
            cmd=[sys.executable,"-B","-c",prog,str(Path(__file__).resolve().parent),str(where),*commands]
            x=subprocess.run(cmd,capture_output=True,check=True,timeout=10,text=True,env={"PATH":os.defpath,"HOME":"/nonexistent"})
            return json.loads(x.stdout)
        self.assertEqual(cli(args.old,["step",str(d),intent,"--now","50","--fault","lost"])["state"],"UNCERTAIN")
        db=d/"synthetic.sqlite"
        saved=json.loads(base.row(db,"select proof from jobs")[0])
        self.assertEqual(cli(args.modal,["step",str(d),intent,"--now","51"])["state"],"RECEIVED")
        self.assertEqual(cli(args.modal,["receipt",str(d),intent]),saved)
        self.assertEqual(cli(args.modal,["step",str(d),intent,"--now","75"])["state"],"RECEIVED")
        self.assertEqual(base.row(db,"select count(*) from jobs"),(1,))
        b=(d/("result-"+intent)/a.MANIFEST).read_bytes()
        self.assertEqual(base.digest(b),saved["result_sha256"]);self.assertEqual(json.loads(b)["measurements"]["status"],"synthetic")
if __name__=="__main__":
    ap=argparse.ArgumentParser()
    for name in ("kaggle","modal","hf","old","source235"):ap.add_argument("--"+name,type=Path,required=True)
    args=ap.parse_args();sys.addaudithook(base.failnet)
    sys.path[:0]=[str(p.resolve()) for p in (args.kaggle,args.modal,args.hf)]
    import training_kaggle as k, rehearsal as kr, operator_modal as m, artifact as a, storage as s
    up=k.source235(args.source235)
    base.k,base.kr,base.m,base.a,base.s,base.up=k,kr,m,a,s,up
    unittest.main(argv=[sys.argv[0],"-v"])
