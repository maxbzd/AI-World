"""Offline regression checks. No cloud doubles, credentials, model weights or GPU."""
import argparse
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import signal
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch
import unittest

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("pilot",HERE/"pilot.py")
p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
args=argparse.ArgumentParser()
args.add_argument("--src",type=Path,required=True)
args.add_argument("--data",type=Path,required=True)
opts,rest=args.parse_known_args()

def cpu_exit_worker(a, plan, deadline):
    """An OS process exit fixture, not a trainer, model or cloud double."""
    if a.resume:
        (a.out/"entered-second").touch()
        if a.second_code==0:
            export=a.out/"export";export.mkdir()
            (export/"artifact_manifest.json").write_text("{}")
        raise SystemExit(a.second_code)
    if a.marker!="missing":
        payload=b"opaque CPU fixture, not a model"
        h=p.sha(payload)
        (a.out/(h+".pt")).write_bytes(payload if a.marker!="corrupt" else b"damaged")
        runtime={"fixture":"cpu-process-exit"}
        data={"baseline.json":{"runtime":runtime},
              "checkpoint.json":{"sha256":h,"step":2},
              "step-2.json":{"nonce":a.nonce,"checkpoint":h,"step":2,"segment":1},
              "stage-two.json":{"checkpoint":h,"step":2,"nonce":"stale" if a.marker=="stale" else a.nonce,"runtime":runtime}}
        for n,v in data.items(): (a.out/n).write_text(json.dumps(v))
    if a.first_code<0: os.kill(os.getpid(),-a.first_code)
    raise SystemExit(a.first_code)

class Pilot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blobs=p.loader(opts.src)
        cls.plan,cls.sample,cls.ids=p.input_counts(opts.data,opts.src,cls.blobs)
    def test_offline_plan(self):
        self.assertEqual(self.plan["recipe_sha256"],"15c8015bc8a7962f06e8f0403899e1274e5732002fd5ff889b1b86978dae1d98")
        self.assertEqual(self.plan["base_model"]["revision"],p.MODEL)
        self.assertEqual([len(self.sample[k]) for k in ("train","validation")],[32,8])
    def test_actual_worker_overlay(self):
        b=p.instrument(self.blobs["worker.py"]);self.assertIn(b"observer.restored(step, h, runtime)",b)
        self.assertLess(b.index(b"        checkpoint(step)"),b.index(b"observer.committed(torch,step,batch"))
        self.assertEqual(p.sha(b),"258fff51d54705c4d39bcd5272aacf42cb375f111202dd16951950cace5a3081")
    def test_worker_drift_fails_before_exec(self):
        with self.assertRaisesRegex(ValueError,"worker pin"): p.instrument(self.blobs["worker.py"]+b" ")
    def test_reject_linked_source(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"worker.py";f.symlink_to(opts.src/"worker.py")
            with self.assertRaisesRegex(ValueError,"linked"): p.checked(f,p.SRC[f.name],2**20)
    def test_reject_other_manifest_before_parsing(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/"manifest.json").write_text("{}")
            with self.assertRaisesRegex(ValueError,"SHA256 mismatch"):p.input_counts(Path(d),opts.src,self.blobs)
    def test_empty_receipt_is_not_a_run(self):
        c,_,_=p.parts(opts.src,self.blobs)
        with tempfile.TemporaryDirectory() as d, self.assertRaisesRegex(ValueError,"missing"):
            p.aggregate(c,Path(d),self.plan,"unused")
    def test_cannot_invoke_gpu_via_env_or_cli(self):
        os.environ["APPROVED_CONTROL_SHA256"]="0"*64
        try:
            with contextlib.redirect_stderr(io.StringIO()) as e:
                rv=p.main(["run","--permit","/nonexistent","--control","/nonexistent","--out","/must-not-create"])
            self.assertEqual(rv,2);self.assertIn("disabled:",e.getvalue())
            self.assertIsNone(p.APPROVED_CONTROL_SHA256);self.assertIsNone(p.APPROVED_FINAL_IMAGE)
        finally: del os.environ["APPROVED_CONTROL_SHA256"]
    def test_control_is_not_admitted(self):
        with self.assertRaisesRegex(ValueError,"disabled"):p.checked_control(None,None,self.plan,self.blobs)
    def test_expired_window_cannot_resume(self):
        with self.assertRaisesRegex(ValueError,"expired"):p.clockcheck(1)
    def test_wrong_or_missing_continuation_marker(self):
        c,_,_=p.parts(opts.src,self.blobs)
        with tempfile.TemporaryDirectory() as d:
            out=Path(d);o=p.Observation(c,out,"actual",True,1)
            with self.assertRaisesRegex(ValueError,"missing"):o.restored(2,"aa",{})
            c.save(out/"stage-two.json",dict(checkpoint="aa",step=2,nonce="old",runtime={}))
            with self.assertRaisesRegex(ValueError,"resume did not"):o.restored(2,"aa",{})
    def test_invalid_checkpoint_position(self):
        c,_,_=p.parts(opts.src,self.blobs)
        with tempfile.TemporaryDirectory() as d:
            out=Path(d);o=p.Observation(c,out,"actual",True,1)
            c.save(out/"stage-two.json",dict(checkpoint="bb",step=2,nonce="actual",runtime={}))
            with self.assertRaisesRegex(ValueError,"resume did not"):o.restored(2,"aa",{})
            with self.assertRaisesRegex(ValueError,"unexpected start"):o.start(None,4)
            self.assertFalse((out/"restored.json").exists())
    def test_no_optimizer_access_to_public_dev(self):
        train,dev=self.sample.values()
        self.assertTrue({r["family_id"] for r in train}.isdisjoint(r["family_id"] for r in dev))
        self.assertTrue(all(r["split"]=="validation" for r in dev))
    def test_supervisor_overlay_refuses_modified_upstream(self):
        b=p.instrument_supervisor(self.blobs["prepare.py"])
        self.assertIn(b"classify_child_exit(proc.exitcode, complete, a.resume)",b)
        self.assertEqual(p.sha(b),"617af69920f9add80767e9720ad3667efd0dbe23a13bce41c3871beae3f711c2")
        with self.assertRaisesRegex(ValueError,"supervisor pin"):p.instrument_supervisor(self.blobs["prepare.py"]+b" ")
    def run_cpu_segments(self,codec,marker="valid",second_code=0,expected_error=None,enters_second=False):
        c,cp,prep=p.parts(opts.src,self.blobs)
        with tempfile.TemporaryDirectory() as dirname:
            d=Path(dirname);snap=d/"snapshot";snap.mkdir()
            (d/"permit").write_text("{}");(d/"proof").write_text("{}")
            a=SimpleNamespace(snapshot=snap,out=d/"run",permit=d/"permit",data=opts.data,code_proof=d/"proof",
                              resume=False,nonce="cpu-fixture",first_code=codec,marker=marker,second_code=second_code)
            deadline=int(time.time())+30
            # Isolate resource/proof dependencies; execute both real supervisor process/join paths.
            # These empty test files are not an operator permit or Git proof.
            with patch.object(prep,"child",cpu_exit_worker), patch.object(cp,"verify"), \
                 patch.object(prep,"permit",return_value={"deadline_unix":deadline}), \
                 patch.object(prep,"memory_available",return_value=16*c.GIB), \
                 patch.object(prep.shutil,"disk_usage",return_value=SimpleNamespace(free=20*c.GIB)):
                if expected_error:
                    with self.assertRaisesRegex(ValueError,expected_error):p.run_segments(a,self.plan,{"host_ram_gib":8},prep,c,deadline)
                else:p.run_segments(a,self.plan,{"host_ram_gib":8},prep,c,deadline)
            self.assertEqual((a.out/"stage-two.json").is_file(),marker!="missing")
            self.assertEqual((a.out/"entered-second").is_file(),enters_second)
            self.assertEqual(a.resume,enters_second)
    def test_real_exit_75_with_verified_checkpoint_can_continue(self):
        self.run_cpu_segments(75,enters_second=True)
    def test_real_sigkill_after_valid_marker_refuses_resume(self):
        self.run_cpu_segments(-signal.SIGKILL,expected_error="worker exit -9")
    def test_other_real_exit_statuses_with_same_marker_refuse_resume(self):
        for code in (0,1,2,74,76,137,-signal.SIGTERM):
            with self.subTest(exitcode=code):self.run_cpu_segments(code,expected_error=f"worker exit {code}")
    def test_real_exit_75_without_matching_marker_or_checkpoint_refuses_resume(self):
        for marker,error in (("missing","missing"),("stale","invalid deliberate pause marker"),("corrupt","checkpoint corruption before resume")):
            with self.subTest(marker=marker):self.run_cpu_segments(75,marker=marker,expected_error=error)
    def test_real_exit_75_on_second_segment_is_not_completion(self):
        self.run_cpu_segments(75,second_code=75,expected_error="second segment did not complete",enters_second=True)
    def test_dependency_and_image_locks(self):
        lock=(HERE/"wheels.lock").read_text().splitlines()
        direct=dict(re.match(r"([\w-]+)==([^ ]+)",r).groups() for r in lock)
        self.assertEqual(len(direct),len(lock))
        for line in lock:
            self.assertTrue(all(re.fullmatch("--hash=sha256:[0-9a-f]{64}",h) for h in line.split()[1:]))
        for l in self.blobs["requirements.txt"].decode().splitlines():
            if l.startswith("#") or not l.strip():continue
            n,v=l.split("==")
            if n!="torch":self.assertEqual(direct[n],v)
        docker=(HERE/"Dockerfile.operator").read_text()
        self.assertIn("FROM "+p.BASE_IMAGE+"\n",docker)
        self.assertNotIn("latest",docker);self.assertIn("--require-hashes",docker)

if __name__=="__main__":unittest.main(argv=[sys.argv[0],*rest])
