import dataclasses
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
import torch
from cpu_fixture import TARGET, ByteTokenizer, factory, fixture_files, rule_fn, score_fn
from train204 import *

class Test204(unittest.TestCase):
    def setUp(self):
        torch.set_num_threads(1)
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name); self.data=self.root/"data";self.h=fixture_files(self.data)
        self.ds=dataset_from(self.data,"0"*40,self.h)
        self.cfg=Config(fixture=True,steps=3,accum=2,eval_count=2,max_new=4)
    def execute(self,d="run",cfg=None,**kw):
        return run(factory,self.ds,self.root/d,cfg or self.cfg,rule_fn,score_fn,**kw)
    def test_export_resume(self):
        a=self.execute()
        self.assertTrue(a["reload_exact"]);self.assertGreater(a["logit_max_change"],0)
        self.assertEqual(a["average_score"],{"rules":1,"base":0,"adapter":0})
        self.assertTrue(all(x["status"]=="invalid_output" for x in a["rows"] if x["method"]!="rules"))
        self.assertEqual(self.execute("restart",pause_after=1)["state"],"paused")
        self.assertFalse((self.root/"restart/fixture-adapter.zip").exists())
        b=self.execute("restart",resume=True)
        self.assertEqual(a["step_losses"],b["step_losses"])
        self.assertEqual(a["logit_max_change"],b["logit_max_change"])
        with zipfile.ZipFile(self.root/"run/fixture-adapter.zip") as z, zipfile.ZipFile(self.root/"restart/fixture-adapter.zip") as w:
            self.assertEqual(set(z.namelist()),{"adapter_config.json","adapter_model.safetensors","manifest.json"})
            for f in z.namelist(): self.assertEqual(z.read(f),w.read(f))
        self.assertFalse((self.root/"run/adapter.zip").exists())
    def test_resume_binding(self):
        self.execute(pause_after=1)
        with self.assertRaisesRegex(ValueError,"checkpoint identity"):self.execute(cfg=dataclasses.replace(self.cfg,lr=.002),resume=True)
    def test_no_gpu_preflight(self):
        if torch.cuda.is_available(): self.skipTest("CPU negative control")
        with self.assertRaisesRegex(ValueError,"4B requires"):self.execute(cfg=dataclasses.replace(self.cfg,fixture=False))
        self.assertFalse((self.root/"run/adapter.zip").exists())
    def test_clean_factory(self):
        i=0
        def wrong():
            nonlocal i
            model,tok=factory(); i+=1
            if i==2:
                with torch.no_grad():model.lm_head.weight.zero_()
            return model,tok
        with self.assertRaises(AssertionError):
            run(wrong,self.ds,self.root/"bad",self.cfg,rule_fn,score_fn)
        self.assertFalse((self.root/"bad/fixture-adapter.zip").exists())
    def test_no_private_fields(self):
        t=ByteTokenizer()
        ids,labels=encode(t,*self.ds["train"][0],512)
        prefix_len=len(prefix(t,self.ds["train"][0][0]))
        self.assertEqual(labels[:prefix_len],[-100]*prefix_len)
        self.assertEqual(labels[prefix_len:],ids[prefix_len:])
        self.assertNotIn("SCORER_ONLY_123",t.decode(ids))
        self.assertEqual(labels[-1],t.eos_token_id)
        with self.assertRaisesRegex(ValueError,"sequence budget"):encode(t,*self.ds["train"][0],prefix_len)
    def test_digests(self):
        f=self.data/"train_targets.jsonl"; f.write_bytes(f.read_bytes()+b"\n")
        with self.assertRaisesRegex(ValueError,"digest"):dataset_from(self.data,"0"*40,self.h)
    def test_heldout_family(self):
        f=self.data/"validation.jsonl"
        f.write_text(f.read_text().replace('"family_id":"2"','"family_id":"0"'))
        self.h[f.name]=digest(f.read_bytes())
        with self.assertRaisesRegex(ValueError,"family leakage"):dataset_from(self.data,"0"*40,self.h)
    def test_test_never_opened(self):
        (self.data/"test.jsonl").write_bytes(b"not even json")
        self.assertEqual(dataset_from(self.data,"0"*40,self.h),self.ds)
    def test_deny_test_targets(self):
        f=self.data/"train_targets.jsonl"
        f.write_bytes(f.read_bytes()+canon(dict(case_id="2",output=TARGET))+b"\n")
        self.h[f.name]=digest(f.read_bytes())
        with self.assertRaisesRegex(ValueError,"unaligned"):dataset_from(self.data,"0"*40,self.h)
    def test_timeout(self):
        def slow():
            m,t=factory()
            time.sleep(1.02)
            return m,t
        with self.assertRaisesRegex(TimeoutError,"budget"):
            run(slow,self.ds,self.root/"slow",dataclasses.replace(self.cfg,seconds=1),rule_fn,score_fn)
        self.assertFalse((self.root/"slow/fixture-adapter.zip").exists())

    def test_resume_after_export_failure(self):
        # Simulate interruption after all optimizer steps but before publish.
        from unittest.mock import patch
        with patch("train204.zipfile.ZipFile",side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError,"disk full"):self.execute()
        (self.root/"run/progress.json").unlink()
        self.assertTrue(self.execute(resume=True)["reload_exact"])

    def test_nonfinite_score_rejected(self):
        with self.assertRaisesRegex(ValueError,"bad score"):
            run(factory,self.ds,self.root/"bad",self.cfg,rule_fn,lambda r,o:float("nan"))
        self.assertFalse((self.root/"bad/fixture-adapter.zip").exists())

    def test_offline(self):
        import socket
        from unittest.mock import patch
        with patch.object(socket.socket, "connect",side_effect=AssertionError("external network")):
            self.assertTrue(self.execute()["reload_exact"])

    def test_4b_pin(self):
        with self.assertRaisesRegex(ValueError,"manifest"):make_4b_factory(self.root,{},None)
    def test_limits(self):
        for p in (dict(steps=0),dict(accum=-1),dict(rank=512),dict(seconds=9999),dict(lr=float("nan"))):
            with self.assertRaises(ValueError):check_config(dataclasses.replace(self.cfg,**p))
    def test_duplicate_id(self):
        f=self.data/"validation.jsonl";f.write_bytes(f.read_bytes()+f.read_bytes())
        self.h[f.name]=digest(f.read_bytes())
        with self.assertRaisesRegex(ValueError,"duplicate id"):dataset_from(self.data,"0"*40,self.h)
if __name__=="__main__":unittest.main()
