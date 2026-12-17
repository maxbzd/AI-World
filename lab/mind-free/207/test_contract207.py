import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import operator207 as op
import package207
import receipt207
import smoke207

class Format(unittest.TestCase):
    def build(self):
        self.data=op.fake_result({"run_id":"contract"})
        return json.loads(self.data["report.json"])
    def parse(self,r):
        rep=op.enc(r);return smoke207.validate(rep,self.data["summary.csv"],"contract",
              {"report.json":op.sha(rep),"summary.csv":op.sha(self.data["summary.csv"])})
    def summarize(self,r):
        # Rebuild all enclosing integrity metadata; only content validation can refuse.
        self.data["summary.csv"]=f"method,status,count\nrules,ok,{len(r['rows'])}\n".encode()
        r["planned_rows"]=len(r["rows"])
        r["summary_sha256"]=op.sha(self.data["summary.csv"])
        return self.parse(r)

    def test_real_format(self):
        result=self.parse(self.build())
        self.assertEqual(result["rules_rows"],3)
        self.assertFalse(result["launch_authorization"])
        self.assertEqual(result["smoke_contract_commit"],smoke207.CONTRACT_COMMIT)

    def test_same_attempts_in_different_order(self):
        r=self.build();r["rows"].reverse()
        self.assertEqual(self.parse(r)["rules_rows"],3)

    def test_false_success_null_with_matching_hashes(self):
        r=self.build();r["rows"][0]["output"]=None
        with self.assertRaisesRegex(ValueError,"invalid answer fields"):self.summarize(r)

    def test_false_success_bad_shape_with_matching_hashes(self):
        for value in ([], "", {}, {"intent":"Valid","rationale":"Valid","abstain":False},
                      {"intent":"Valid","rationale":"Valid","first_step":"Valid","abstain":False,"extra":"no"}):
            with self.subTest(value=value):
                r=self.build();r["rows"][0]["output"]=value
                with self.assertRaisesRegex(ValueError,"invalid answer fields"):self.summarize(r)

    def test_false_success_bad_abstain_with_matching_hashes(self):
        for value in (0,1,"false",None):
            with self.subTest(value=value):
                r=self.build();r["rows"][0]["output"]["abstain"]=value
                with self.assertRaisesRegex(ValueError,"invalid abstain flag"):self.summarize(r)

    def test_false_success_bad_text_with_matching_hashes(self):
        for field in ("intent","first_step","rationale"):
            for value in ("", " \t", "x"*2001, True, None, 4):
                with self.subTest(field=field,value=repr(value)[:25]):
                    r=self.build();r["rows"][0]["output"][field]=value
                    with self.assertRaisesRegex(ValueError,"invalid answer text"):self.summarize(r)

    def test_text_at_pinned_boundary(self):
        r=self.build();r["rows"][0]["output"]["rationale"]="я"*2000
        self.assertEqual(self.summarize(r)["rules_rows"],3)

    def test_wrong_case_with_matching_hashes_and_count(self):
        r=self.build();r["rows"][0]["case_id"]="unlisted-but-plausible"
        with self.assertRaisesRegex(ValueError,"unplanned smoke attempt"):self.summarize(r)

    def test_wrong_seed_with_matching_hashes_and_count(self):
        r=self.build();r["rows"][0]["seed"]=203
        with self.assertRaisesRegex(ValueError,"unplanned smoke attempt"):self.summarize(r)

    def test_noninteger_seed(self):
        r=self.build();r["rows"][0]["seed"]=202.0
        with self.assertRaisesRegex(ValueError,"unexpected row"):self.summarize(r)

    def test_duplicate_with_matching_hashes_and_count(self):
        r=self.build();r["rows"][2]=r["rows"][0]
        with self.assertRaisesRegex(ValueError,"duplicate attempt"):self.summarize(r)

    def test_missing_and_extra_with_matching_counts_and_hashes(self):
        for adjust in (lambda rows:rows.pop(),lambda rows:rows.append(rows[0])):
            r=self.build();adjust(r["rows"])
            with self.assertRaisesRegex(ValueError,"wrong smoke attempt count"):self.summarize(r)

    def test_manifest_ok_but_ingest_refuses_null_output(self):
        r=self.build();r["rows"][0]["output"]=None
        self.data["report.json"]=op.enc(r)
        b={"run_id":"contract"};digest="d"*64
        rec={"bundle":digest,"run_id":"contract","job":"mock-job-1","version":1,"files":op.manifest(self.data)}
        with self.assertRaisesRegex(ValueError,"invalid answer fields"):
            op.ingest(b,digest,rec,self.data)
    def test_mismatch(self):
        r=self.build();self.data["summary.csv"]=b"method,status,count\nrules,ok,7\n"
        r["summary_sha256"]=op.sha(self.data["summary.csv"])
        with self.assertRaises(ValueError):self.parse(r)
    def test_non_success_states_not_quality(self):
        for state in ("blocked","incomplete","baseline_complete"):
            r=self.build();r["state"]=state
            with self.assertRaises(ValueError):self.parse(r)

class Protocol(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name);self.root=self.path/"state";op.init(self.root)
    def test_cycle_tokenless_reader(self):
        with patch.dict(os.environ,{},clear=True):
            for args in (["allow-mock"],["cycle"]):
                subprocess.check_call([sys.executable,"-I",op.__file__,args[0],str(self.root)],stdout=subprocess.DEVNULL)
            out=json.loads(subprocess.check_output([sys.executable,"-I",receipt207.__file__,str(self.root)]))
        self.assertEqual(out["phase"],"complete");self.assertTrue(out["fixture_only"])
        self.assertNotIn("job",out);self.assertNotIn("rows",out)
    def test_do_not_reuse_a_legacy_completed_receipt(self):
        with op.db(self.root/"ledger.sqlite") as c:
            c.execute("insert into run values(1,'x','x','complete',0,0,0,0,null,null,null,?)",
               (op.enc({"fixture_only":True,"bundle_sha256":"a"*64,"external_calls":0,
                        "gpu_seconds":0,"attempts":{"rules":1}}),))
        state=op.status(self.root)
        self.assertEqual(state["phase"],"rejected")
        self.assertIsNone(state["handoff"])
        self.assertEqual(receipt207.summary(self.root),{"phase":"rejected","legacy_receipt":True})
        op.tick(self.root,1)
        with op.db(self.root/"service.sqlite") as c:
            self.assertEqual(c.execute("select count(*) from job").fetchone()[0],0)
    def test_process_without_socket(self):
        code="""import sys,runpy
def audit(event,args):
 if event.startswith('socket.'):raise RuntimeError('network disabled')
sys.addaudithook(audit)
sys.argv=sys.argv[1:];runpy.run_path(sys.argv[0],run_name='__main__')"""
        for cmd in ("allow-mock","cycle","status"):
            subprocess.check_call([sys.executable,"-I","-c",code,op.__file__,cmd,str(self.root)],stdout=subprocess.DEVNULL)
        self.assertEqual(op.status(self.root)["phase"],"complete")
    def test_exact_local_source_and_receipt(self):
        repo=self.path/"repo";repo.mkdir()
        def git(*args):return subprocess.check_output(["git","-C",str(repo),"-c","user.name=Fixture",
            "-c","user.email=fixture@invalid.example","-c","commit.gpgsign=false",*args],stderr=subprocess.DEVNULL)
        git("init","-q");n=repo/package207.NB_PATH;n.parent.mkdir(parents=True);n.write_text('{"nbformat":4,"cells":[]}')
        git("add",".");git("commit","-qm","synthetic");commit=git("rev-parse","HEAD").decode().strip()
        r={"issuer":206,"commit":commit,"decision":"admit","files":{package207.NB_PATH:op.sha(n.read_bytes())},
           "model_revision":op.REV,"run_mode":"smoke","assertions":["synthetic","offline","no_secrets","no_telemetry","no_paid_calls"]}
        p=self.path/"private-mock-admission.json";op.put(p,r);pinned=op.sha(p.read_bytes())
        n.write_text("modified working tree must be ignored")
        self.assertFalse(package207.verify(repo,p,pinned,commit)["live_launch_enabled"])
        for bad in ("0"*40,):
            with self.assertRaises(ValueError):package207.verify(repo,p,pinned,bad)
        r["decision"]="rejected";op.put(p,r)
        for h in (pinned,op.sha(p.read_bytes())):
            with self.assertRaises(ValueError):package207.verify(repo,p,h,commit)
    def test_no_reporting_raw_data(self):
        with op.db(self.root/"ledger.sqlite") as c:
            c.execute("insert into run values(1,'x','x','complete',0,0,0,0,null,null,null,?)",
               (op.enc({"fixture_only":False,"extra":"untrusted info"}),))
        with self.assertRaises(ValueError):receipt207.summary(self.root)

if __name__=="__main__":unittest.main()
