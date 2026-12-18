"""Offline regression checks. No cloud doubles, credentials, model weights or GPU."""
import argparse
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("pilot",HERE/"pilot.py")
p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
args=argparse.ArgumentParser()
args.add_argument("--src",type=Path,required=True)
args.add_argument("--data",type=Path,required=True)
opts,rest=args.parse_known_args()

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
