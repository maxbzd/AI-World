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
    def test_real_format(self):
        self.assertFalse(self.parse(self.build())["launch_authorization"])
    def test_duplicate_and_missing(self):
        for mutation in (lambda r:r.update(planned_rows=0),lambda r:(r["rows"].extend(r["rows"]),r.update(planned_rows=2))):
            r=self.build();mutation(r)
            with self.assertRaises(ValueError):self.parse(r)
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
