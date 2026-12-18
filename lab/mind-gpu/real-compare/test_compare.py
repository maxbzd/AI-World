"""Mutation tests of actual recorded outputs; no fixture service or new inference."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import compare as c

class CompareTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b,cls.s=c.protocol(os.environ["BENCH205_DIR"])

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.d=Path(self.tmp.name)/"copy"
        shutil.copytree(c.ROOT/"evidence",self.d)
        self.case=self.s["cases"][0]
        self.cid=self.case["id"]

    def path(self,ext):
        return self.d/(self.cid+"."+ext)

    def get(self,ext):
        return json.loads(self.path(ext).read_bytes())

    def put(self,ext,value):
        self.path(ext).write_bytes(self.b.raw(value))

    def calc(self):
        return c.replay(self.b,self.s,self.d)[1]

    def cli(self,*extra):
        return subprocess.run([sys.executable,"-B",str(c.ROOT/"compare.py"),"replay",os.environ["BENCH205_DIR"],str(self.d),*extra],capture_output=True)

    def changed_raw(self,**kw):
        d=self.get("response");d.update(kw);self.put("response",d)
        receipt=self.get("receipt");receipt["response_sha256"]=c.filehash(self.path("response"));self.put("receipt",receipt)

    def test_complete(self):
        self.assertEqual(self.cli("--sealed").returncode,0)
        q=self.calc()
        self.assertEqual(q["flow"]["q05"],{"planned":8,"primary":{"primary_text":8},"fallback":0,"retry":0})
        self.assertEqual(q["collection"]["game_events"],0)
        self.assertTrue(all(v["mean"] is None and v["decision"]=="no_data" for xs in q["comparisons"].values() for v in xs.values()))

    def test_tampered_request(self):
        self.put("request",{})
        with self.assertRaisesRegex(ValueError,"request not registered"):self.calc()

    def test_missing_slot_denominator(self):
        for x in ("receipt","response","request"):self.path(x).unlink()
        q=self.calc()["flow"]["q05"]
        self.assertEqual(q["planned"],8)
        self.assertEqual(q["primary"],{"not_sent":1,"primary_text":7})

    def test_interrupted_is_not_an_excuse_to_retry(self):
        self.path("receipt").unlink();self.path("response").unlink()
        q=self.calc()["flow"]["q05"]
        self.assertEqual((q["primary"]["error"],q["retry"],q["fallback"]),(1,0,0))

    def test_timeout(self):
        self.path("response").unlink();r=self.get("receipt");r.update(outcome="timeout");r.pop("response_sha256");r.pop("http");self.put("receipt",r)
        self.assertEqual(self.calc()["flow"]["q05"]["primary"],{"timeout":1,"primary_text":7})

    def test_empty_output(self):
        self.changed_raw(content=" \n")
        self.assertEqual(self.calc()["flow"]["q05"]["primary"]["invalid"],1)

    def test_forged_model(self):
        self.changed_raw(model="qwen3-0.6b")
        self.assertEqual(self.calc()["flow"]["q05"]["primary"]["invalid"],1)

    def test_changed_decoder(self):
        x=self.get("response")["generation_settings"];x["temperature"]=1
        self.changed_raw(generation_settings=x)
        self.assertEqual(self.calc()["flow"]["q05"]["primary"]["invalid"],1)

    def test_response_from_different_case(self):
        self.changed_raw(prompt="same length is not equal")
        self.assertEqual(self.calc()["flow"]["q05"]["primary"]["invalid"],1)

    def test_mixed_process(self):
        self.changed_raw(model=c.MODEL+"-"+"0"*24)
        with self.assertRaisesRegex(ValueError,"mixed process"):self.calc()

    def test_forged_locally_rehashed_response(self):
        self.changed_raw(content="Invented text that satisfies the shape but not the external seal.")
        self.assertNotEqual(self.cli("--sealed").returncode,0)

    def test_unknown_blob(self):
        (self.d/"extra").touch()
        with self.assertRaisesRegex(ValueError,"unexpected evidence"):self.calc()

    def test_rules_replacement(self):
        p=self.d/"attempts.json";data=json.loads(p.read_bytes())
        for row in data:
            if row["arm"]=="rules":row["text"]="Другой ответ";break
        with self.assertRaisesRegex(ValueError,"primary rules text"):self.b.ledger(self.s,data,[])
        p.write_bytes(self.b.raw(data));self.assertNotEqual(self.cli().returncode,0)

    def test_refuse_existing_collection_without_generation(self):
        p=subprocess.run([sys.executable,"-B",str(c.ROOT/"compare.py"),"collect",os.environ["BENCH205_DIR"],str(self.d),"--server","unused","--weight","unused"],capture_output=True)
        self.assertIn(b"refuse reuse",p.stderr)

    def test_wrong_helper(self):
        (Path(self.tmp.name)/"bench.py").write_text('raise Exception("not executed")')
        with self.assertRaisesRegex(ValueError,"wrong #205"):c.protocol(self.tmp.name)
