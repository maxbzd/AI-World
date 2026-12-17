"""Offline tests exercise cells from the distributed artifact, not an imported source copy."""
import json
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from build import ROOT, build

NB=ROOT/"AI-World-Mind.ipynb"
CELLS=[(c["id"],"".join(c["source"])) for c in json.loads(NB.read_bytes())["cells"] if c["cell_type"]=="code"]
def cells():
    ns={}
    for ident,src in CELLS[:-1]: exec(compile(src,ident,"exec"),ns)
    return ns
def launch(ns):
    exec(compile(CELLS[-1][1],"run","exec"),ns)

class NotebookEntry(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory(); self.addCleanup(self.t.cleanup)
        self.dest=Path(self.t.name)
        p=patch.dict(os.environ,{"MIND_MODE":"smoke","MIND_RUN_ID":"offline-test","MIND_OUTPUT_DIR":str(self.dest)})
        p.start(); self.addCleanup(p.stop)
        self.ns=cells()
    def reports(self):
        r=json.loads((self.dest/"report.json").read_bytes())
        self.assertEqual(r["summary_sha256"],hashlib.sha256((self.dest/"summary.csv").read_bytes()).hexdigest())
        return r
    def test_build(self):
        self.assertEqual(build(),NB.read_bytes())
    def test_smoke_no_network(self):
        with patch("socket.socket",side_effect=AssertionError("network")):
            launch(self.ns)
        r=self.reports()
        self.assertEqual((r["state"],len(r["rows"]),r["real_model_calls"]),("smoke_complete",3,0))
        self.assertFalse((self.dest/"adapter.zip").exists())
        self.assertEqual(r["rows"][-1]["output"]["abstain"],True)
    def test_complete_resume(self):
        launch(self.ns); a=self.reports()["rows"]
        with patch.dict(self.ns,{"rule":lambda _:self.fail("duplicated computation")}): launch(self.ns)
        self.assertEqual(a,self.reports()["rows"])
    def test_interrupted_resume(self):
        fn=self.ns["rule"]; seen=[]
        def stop(x):
            if seen: raise KeyboardInterrupt()
            seen.append(x); return fn(x)
        with patch.dict(self.ns,{"rule":stop}),self.assertRaises(KeyboardInterrupt):launch(self.ns)
        self.assertFalse((self.dest/"report.json").exists())
        def resume(x):
            self.assertNotIn(x,seen);seen.append(x);return fn(x)
        with patch.dict(self.ns,{"rule":resume}): launch(self.ns)
        self.assertEqual(len(seen),3);self.assertEqual(len(self.reports()["rows"]),3)
    def test_corrupt_digest(self):
        launch(self.ns);p=self.dest/".mind-checkpoint.json";d=json.loads(p.read_bytes())
        d["payload"]["rows"][0]["status"]="oom";p.write_text(json.dumps(d))
        with self.assertRaisesRegex(ValueError,"corrupt"):launch(self.ns)
    def test_duplicate_with_rehashed_payload(self):
        launch(self.ns);p=self.dest/".mind-checkpoint.json";d=json.loads(p.read_bytes())
        d["payload"]["rows"][1]=d["payload"]["rows"][0]
        d["digest"]=self.ns["sha"](self.ns["enc"](d["payload"]));p.write_text(json.dumps(d))
        with self.assertRaisesRegex(ValueError,"order"):launch(self.ns)
    def test_run_collision(self):
        launch(self.ns); state=(self.dest/"report.json").read_bytes()
        with patch.dict(os.environ,{"MIND_RUN_ID":"different"}),self.assertRaisesRegex(ValueError,"other_run"):launch(self.ns)
        self.assertEqual(state,(self.dest/"report.json").read_bytes())
    def test_mode_collision(self):
        launch(self.ns)
        with patch.dict(os.environ,{"MIND_MODE":"train"}),self.assertRaisesRegex(ValueError,"other_run"):launch(self.ns)
    def test_no_train(self):
        with patch.dict(os.environ,{"MIND_MODE":"train"}):launch(self.ns)
        r=self.reports(); self.assertEqual((r["state"],r["rows"],r["real_model_calls"]),("blocked",[],0))
    def test_offline_preflight(self):
        with patch.dict(os.environ,{"MIND_MODE":"baseline"}),patch.dict(self.ns,{"version":lambda _:None}):launch(self.ns)
        r=self.reports();self.assertTrue(r["reason"].startswith("package_version_"))
        self.assertEqual((r["state"],len(r["rows"]),r["real_model_calls"]),("blocked",3,0))
    def test_broken_backend(self):
        with patch.dict(os.environ,{"MIND_MODE":"baseline"}),patch.dict(self.ns,{"open_model":lambda *args:lambda s:{"abstain":False}}):
            launch(self.ns)
        r=self.reports();self.assertEqual(r["state"],"incomplete")
        self.assertEqual([x["status"] for x in r["rows"][3:]],["invalid_output"]*3)
    def test_real_oom_is_blocked(self):
        def fail(_): raise MemoryError()
        with patch.dict(os.environ,{"MIND_MODE":"baseline8"}),patch.dict(self.ns,{"open_model":lambda *args:fail}):
            launch(self.ns)
        r=self.reports();self.assertEqual((r["state"],len(r["rows"]),r["rows"][-1]["status"]),("blocked",4,"oom"))
    def test_payload(self):
        for case in self.ns["CASES"]:
            inp=self.ns["prompt"](case["input"])
            self.assertEqual(inp[-1]["content"],case["input"])
            self.assertNotIn(case["rubric"][0],str(inp))
    def test_reject_empty_input_even_if_format_would_otherwise_pass(self):
        with patch.dict(self.ns,{"CASES":[]}), self.assertRaisesRegex(ValueError,"invalid_case_set"):
            launch(self.ns)
    def test_duplicate_case_ids(self):
        case=self.ns["CASES"][0]
        with patch.dict(self.ns,{"CASES":[case,case]}), self.assertRaisesRegex(ValueError,"invalid_case_set"):
            launch(self.ns)
    def test_estimate_limits_generation(self):
        calls=[]
        def slow(s):
            calls.append(s)
            return self.ns["rule"](s)
        # After the first generation, the clock crosses the preflight ceiling.
        ticks=iter([0.0]+[0.0]*9+[1.0,1.0,121.0,121.0])
        with patch.dict(os.environ,{"MIND_MODE":"baseline"}),patch.dict(self.ns,{"open_model":lambda *args:slow}),patch("time.monotonic",side_effect=lambda:next(ticks,121.0)):
            launch(self.ns)
        r=self.reports()
        self.assertEqual((r["state"],len(calls)),("blocked",1))
    def test_unknown_mode(self):
        with patch.dict(os.environ,{"MIND_MODE":"shell"}),self.assertRaisesRegex(ValueError,"invalid_config"):launch(self.ns)
    def test_wrong_snapshot(self):
        p=self.dest/"foo";p.write_bytes(b"bad")
        with self.assertRaisesRegex(self.ns["Blocked"],"snapshot_digest"):
            self.ns["verify_weights"](self.dest,{"files":{"foo":{"size":3,"digest":"0"*64}}})
    def test_stale_adapter(self):
        (self.dest/"adapter.zip").touch()
        with self.assertRaisesRegex(ValueError,"unexpected_adapter"):launch(self.ns)
    def test_no_spurious_report(self):
        (self.dest/"summary.csv").write_text("old")
        with self.assertRaisesRegex(ValueError,"foreign_outputs"):launch(self.ns)
        self.assertFalse((self.dest/"report.json").exists())
    def test_output_symlink(self):
        (self.dest/"summary.csv").symlink_to(self.dest/"unrelated")
        with self.assertRaisesRegex(ValueError,"symlink"): launch(self.ns)

if __name__=="__main__":unittest.main()
