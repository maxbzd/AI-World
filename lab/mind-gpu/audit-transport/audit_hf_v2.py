"""Independent HF correction checks, separate interpreter per client. No secrets or network."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from audit import synthetic, enc, digest, failnet

REPO="audit/private-fixture"; PARENT="a"*40; REV="b"*40; NOW=500000
FINGER=digest(b"fictional, not a credential")
def folder(path):
    meta={"run_id":"lora-"+"a"*24,"adapter_type":"lora","base_model":{"repo_id":"fixture/small","revision":"1"*40},
          "data":{"train_sha256":"a"*64,"validation_sha256":"b"*64},"recipe_sha256":"8"*64,"code_sha":"7"*40}
    files=synthetic(meta)
    files["metrics.json"]=enc({"synthetic_transport_fixture":True,"training_was_not_run":True})
    m=json.loads(files["artifact_manifest.json"])
    m["measurements"]={"status":"synthetic_fixture","cost_status":"not_measured"}
    for r in m["files"]:
        b=files[r["name"]];r.update(size_bytes=len(b),sha256=digest(b))
    files["artifact_manifest.json"]=enc(m)
    path.mkdir()
    for n,b in files.items():(path/n).write_bytes(b)
    return digest(files["artifact_manifest.json"])
class LocalHub:
    offline_test_double=True
    fingerprint=FINGER
    def __init__(self,state,fault):self.state,self.fault=state,fault
    def info(self,repo,rev):
        with contextlib.closing(sqlite3.connect(self.state)) as db:
            entries=dict(db.execute("select name,length(payload) from complete")) if rev==REV else {}
        return {"id":repo,"type":"model","private":True,"sha":REV if rev==REV else PARENT,"entries":entries}
    def commit(self,repo,parent,paths):
        with contextlib.closing(sqlite3.connect(self.state)) as db,db:
            db.execute("insert into attempted values (1)")
            if self.fault=="accepted":
                db.executemany("insert into complete values (?,?)",paths.items())
        raise TimeoutError("lost ACK")
    def read(self,repo,revision,path,size):
        assert revision==REV
        with contextlib.closing(sqlite3.connect(self.state)) as db:
            return db.execute("select payload from complete where name=?",(path,)).fetchone()[0]
def client(d,jid,pin,fault):
    journal=s.IntentJournal(d/"ledger",jid)
    hub=LocalHub(d/"fake.sqlite",fault)
    @contextlib.contextmanager
    def grant(repo,parent,pin,budget):
        yield {"repo_id":repo,"owner":"audit","credential_scope":[repo],"credential_sha256":FINGER,
               "grant_manifest_sha256":pin,"expected_parent":parent,"verified_at":NOW,"expires_at":NOW+60,
               "account_plan":"free","reserved_free_bytes":budget,"remaining_private_bytes":budget,
               "intent_journal_id":jid,"hard_zero_cost":True,"visibility_locked":True,
               "approved_artifact":True,"verified_training_run":True} # synthetic only!
    try:
        return s.stage(d/"bundle",pin,repo=REPO,parent=PARENT,authority=grant,journal=journal,hub=hub,
                       reconcile_revision=REV if fault=="late" else None,clock=lambda:NOW)
    except a.Blocked as exc:return {"blocked":str(exc)}
class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.d=Path(t.name)
        with contextlib.closing(sqlite3.connect(self.d/"fake.sqlite")) as db,db:
            db.execute("create table attempted(one integer)")
            db.execute("create table complete(name text primary key,payload blob)")
        self.pin=folder(self.d/"bundle")
        self.journal=s.IntentJournal.provision(self.d/"ledger")
    def invoke(self,fault):
        env={"PATH":os.defpath,"HOME":"/nonexistent","HF_HUB_OFFLINE":"1"}
        cmd=[sys.executable,"-B",__file__,str(args.hf),"--child",str(self.d),self.journal.journal_id,self.pin,fault]
        res=subprocess.run(cmd,env=env,check=True,timeout=20,capture_output=True,text=True)
        return json.loads(res.stdout)
    def count(self):
        with contextlib.closing(sqlite3.connect(self.d/"fake.sqlite")) as db:
            return db.execute("select count(*) from attempted").fetchone()[0]
    def test_restart_then_concurrent_stale_readers_do_not_resend(self):
        self.assertIn("unknown_commit",self.invoke("timeout")["blocked"])
        with ThreadPoolExecutor(max_workers=6) as pool:
            vals=list(pool.map(self.invoke,["timeout"]*6))
        self.assertTrue(all(x.get("blocked")=="intent_reserved_reconcile_only" for x in vals))
        self.assertEqual(self.count(),1)
    def test_six_fresh_competing_processes_at_most_one_call(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            vals=list(pool.map(self.invoke,["timeout"]*6))
        self.assertEqual(sum(x.get("blocked","").startswith("unknown_commit") for x in vals),1)
        self.assertEqual(self.count(),1)
    def test_accepted_but_invisible_then_late_immutable_receipt(self):
        self.assertIn("unknown_commit",self.invoke("accepted")["blocked"])
        self.assertEqual(self.invoke("timeout")["blocked"],"intent_reserved_reconcile_only")
        result=self.invoke("late")
        self.assertEqual(result["revision"],REV); self.assertEqual(result["repo_id"],REPO)
        self.assertEqual(self.invoke("late"),result); self.assertEqual(self.count(),1)
    def test_offline_fixture_projection_but_both_live_modes_prevent_transfer(self):
        d=self.d/"bundle"
        self.assertEqual(set(a.prepare(d,self.pin)),set(s.PATHS))
        with self.assertRaisesRegex(a.Blocked,"not_a_verified_training_run"):a.prepare(d,self.pin,verified_run_required=True)
        x=json.loads((d/a.MANIFEST).read_bytes())
        x["measurements"]={"status":"verified_local_run","cost_status":"provider_unverified"}
        raw=enc(x);(d/a.MANIFEST).write_bytes(raw)
        with self.assertRaises(a.Blocked):a.prepare(d,digest(raw),verified_run_required=True)
        self.assertEqual(self.count(),0)
if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("hf",type=Path);parser.add_argument("--child",nargs=4)
    args=parser.parse_args();sys.addaudithook(failnet);sys.path.insert(0,str(args.hf.resolve()))
    import storage as s, artifact as a
    if args.child:
        d,jid,pin,fault=args.child
        print(json.dumps(client(Path(d),jid,pin,fault)))
    else:
        unittest.main(argv=[sys.argv[0],"-v"])
