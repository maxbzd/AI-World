import concurrent.futures
import contextlib
import dataclasses
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import journal210 as j
import operator210 as o

class Checks(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)/"job"
        self.t=o.Ticket()

    def step(self,n=1000,**kw):
        return j.step(self.root,self.t,n,**kw)

    def count(self):
        with contextlib.closing(o.connect(self.root/"fake-service.sqlite")) as db:
            return db.execute("select count(*) from remote").fetchone()[0]

    def test_00_live(self):
        with self.assertRaisesRegex(o.Stop,"live"): self.step(live=True)
        self.assertFalse(self.root.exists())

    def test_transport_default_closed(self):
        with self.assertRaisesRegex(o.Stop,"disabled"): o.KaggleClient().push(self.t,3)

    def test_happy_and_reopen(self):
        with patch("socket.socket.connect",side_effect=AssertionError("network")):
            self.assertEqual(self.step(),"SUBMITTED")
            self.assertEqual(self.step(1010),"DONE")
        row=j.inspect(self.root)
        self.assertEqual(row["receipt"]["verified"]["rules_rows"],3)
        self.assertIs(row["receipt"]["cloud_admission"],False)
        self.assertEqual(row["receipt"]["real_gpu_seconds"],0)
        self.assertEqual(self.step(1011),"DONE")
        self.assertEqual(self.count(),1)

    def test_typed_live_guard(self):
        from sdk_conformance import SdkOfflineClient
        with self.assertRaisesRegex(o.Stop,"disabled"): SdkOfflineClient().push(self.t,1)

    def test_reconcile_lost_after(self):
        self.assertEqual(self.step(fault="lost-after"),"INTENT")
        self.assertEqual(self.step(),"SUBMITTED")
        self.assertEqual(self.step(),"DONE")
        self.assertEqual(self.count(),1)

    def test_unknown_after_lost_before(self):
        self.assertEqual(self.step(fault="lost-before"),"INTENT")
        self.assertEqual(self.step(),"BLOCKED")
        self.assertEqual(self.step(),"BLOCKED")
        self.assertEqual(self.count(),0)

    def test_twenty_processes(self):
        cmd=[sys.executable,"-B",str(o.HERE/"journal210.py"),"step",str(self.root)]
        with concurrent.futures.ThreadPoolExecutor(max_workers=20) as ex:
            result=list(ex.map(lambda _:subprocess.run(cmd,capture_output=True,timeout=20),range(20)))
        self.assertEqual([p.returncode for p in result],[0]*20)
        self.assertEqual(self.count(),1)
        self.assertEqual(j.inspect(self.root)["phase"],"DONE")

    def test_changed_ticket(self):
        self.step()
        with self.assertRaisesRegex(o.Stop,"changed"):
            j.step(self.root,dataclasses.replace(self.t,deadline=1500),1001)
        self.assertEqual(self.count(),1)

    def test_foreign_job(self):
        self.step()
        other=dataclasses.replace(self.t,job_key="other",approved_effective_sha256=o.digest(o.source_bytes("other")))
        with self.assertRaisesRegex(o.Stop,"changed"):j.step(self.root,other,1000)
        self.assertEqual(self.count(),1)

    def test_no_clock_rollback(self):
        self.step()
        with self.assertRaisesRegex(o.Stop,"backwards"): self.step(999)

    def test_expired_before_first_signal(self):
        with self.assertRaisesRegex(o.Stop,"expired"): self.step(1600)
        self.assertFalse((self.root/"fake-service.sqlite").exists())

    def test_late_report(self):
        self.step()
        self.assertEqual(self.step(1600),"EXPIRED")
        self.assertIsNone(j.inspect(self.root)["receipt"])

    def test_deadline_during_read(self):
        self.step()
        times=iter([1010,1010,1600])
        self.assertEqual(self.step(1010,clock=lambda:next(times)),"BLOCKED")
        self.assertIn("expired",j.inspect(self.root)["reason"])
        self.assertIsNone(j.inspect(self.root)["receipt"])

    def test_deadline_bounds_timeout(self):
        self.step(1599)
        with contextlib.closing(o.connect(self.root/"fake-service.sqlite")) as db:
            self.assertEqual(o.decode(db.execute("select body from remote").fetchone()[0])["sessionTimeoutSeconds"],1)

    def test_wait_then_complete(self):
        self.step()
        self.assertEqual(self.step(fault="queued"),"WAIT")
        self.assertEqual(self.step(fault="running"),"WAIT")
        self.assertEqual(self.step(),"DONE")
        self.assertEqual(self.count(),1)

    def test_bounded_polls(self):
        self.step()
        for _ in range(8): self.assertEqual(self.step(fault="running"),"WAIT")
        self.assertEqual(self.step(fault="running"),"BLOCKED")
        self.assertEqual(j.inspect(self.root)["polls"],8)
        self.assertEqual(self.count(),1)

    def test_explicit_cancel_after_expiry_seen(self):
        self.step()
        self.assertEqual(self.step(1600),"EXPIRED")
        self.assertEqual(self.step(1601,cancel=True),"CANCEL_REQUESTED")
        self.assertIsNone(j.inspect(self.root)["receipt"])

    def test_read_timeout_never_reopens_submission(self):
        self.step()
        with patch.object(o.KaggleClient,"status",side_effect=TimeoutError):
            self.assertEqual(self.step(),"WAIT")
        self.assertEqual(self.step(),"DONE")
        self.assertEqual(self.count(),1)

    def test_cancel_after_deadline(self):
        self.step()
        self.assertEqual(self.step(1600,cancel=True),"CANCEL_REQUESTED")
        self.assertEqual(self.step(1601),"CANCEL_REQUESTED")
        self.assertEqual(self.count(),1)
        self.assertFalse(j.inspect(self.root)["receipt"])

    def test_cancel_missing_session(self):
        self.step()
        self.assertEqual(self.step(cancel=True,fault="no-session"),"BLOCKED")
        self.assertIn("missing session",j.inspect(self.root)["reason"])

    def test_kernel_id_is_not_session_id(self):
        self.step()
        s=o.LocalProtocol(self.root,self.t.job_key)
        with self.assertRaisesRegex(o.Stop,"unknown session"):
            o.KaggleClient(s).cancel(1,{"ref":o.REF,"version":1,"session":310})

    def test_cancel_cross_version(self):
        self.step()
        s=o.LocalProtocol(self.root,self.t.job_key)
        with self.assertRaisesRegex(o.Stop,"binding"):
            o.KaggleClient(s).cancel(2,s.binding())
        self.assertEqual(s.calls,[])

    def test_interrupted_cancel_unconfirmed(self):
        self.step()
        with patch.object(o.KaggleClient,"cancel",side_effect=SystemExit):
            with self.assertRaises(SystemExit): self.step(cancel=True)
        self.assertEqual(self.step(),"CANCEL_UNKNOWN")
        self.assertEqual(self.count(),1)

    def test_cancel_timeout_never_reopens_submission(self):
        self.step()
        with patch.object(o.KaggleClient,"cancel",side_effect=TimeoutError):
            self.assertEqual(self.step(cancel=True),"CANCEL_UNKNOWN")
        self.assertEqual(self.step(),"CANCEL_UNKNOWN")
        self.assertEqual(self.count(),1)

    def test_foreign_source_after_lost_response(self):
        self.step(fault="lost-after")
        self.assertEqual(self.step(fault="foreign-source"),"BLOCKED")
        self.assertEqual(self.count(),1)

    def test_false_ok_even_with_rehashed_content(self):
        files=o.output_files(self.t.job_key)
        data=o.decode(files["report.json"])
        data["rows"][1]["output"]=None
        files["report.json"]=o.canonical(data)
        self.step()
        s=o.LocalProtocol(self.root,self.t.job_key)
        with patch.object(s,"read",side_effect=lambda url,_:files[url.rsplit("/",1)[1]]):
            with self.assertRaisesRegex(ValueError,"invalid answer"):
                o.KaggleClient(s).fetch(1,{k:o.digest(v) for k,v in files.items()},self.t.job_key)

    def test_oversize_download(self):
        self.step()
        s=o.LocalProtocol(self.root,self.t.job_key)
        with patch.object(s,"read",return_value=b"x"*(o.MAX+1)):
            with self.assertRaisesRegex(o.Stop,"digest"):
                o.KaggleClient(s).fetch(1,{k:o.digest(v) for k,v in o.output_files(self.t.job_key).items()},self.t.job_key)

    def test_tampered_stored_receipt(self):
        self.step(); self.step()
        r=j.inspect(self.root)["receipt"];r["cloud_admission"]=True
        with contextlib.closing(o.connect(self.root/"journal.sqlite")) as db,db:
            db.execute("update job set receipt=?", (o.canonical(r),))
        with self.assertRaisesRegex(o.Stop,"saved receipt"): self.step()

    def test_reject_unknown_but_same_slug_job(self):
        self.step(fault="lost-before")
        s=o.LocalProtocol(self.root,"foreign")
        alt=dataclasses.replace(self.t,job_key="foreign",approved_effective_sha256=o.digest(o.source_bytes("foreign")))
        o.KaggleClient(s).push(alt,10)
        self.assertEqual(self.step(),"BLOCKED")
        self.assertIn("wrong source",j.inspect(self.root)["reason"])

    def test_duplicate_json(self):
        with self.assertRaisesRegex(o.Stop,"duplicate"):o.decode(b'{"ref":1,"ref":2}')

def policy_check(change,reason):
    def test(self):
        with self.assertRaisesRegex(o.Stop,reason):
            j.step(self.root,dataclasses.replace(self.t,**change),1000)
        self.assertFalse(self.root.exists())
    return test

for name,change,reason in [
    ("quota_unknown",{"available_gpu_seconds":None},"quota"),
    ("quota_insufficient",{"available_gpu_seconds":1},"quota"),
    ("timeout_unknown",{"hard_server_limit":None},"limits"),
    ("unknown_privacy",{"private":None},"privacy"),
    ("no_gpu",{"gpu_devices":0},"GPU"),
    ("multiple_gpus",{"gpu_devices":2},"GPU"),
    ("paid",{"price_cents":1},"price"),
    ("unverified_cost",{"price_cents":False},"price"),
    ("different_revision",{"revision":"b"*40},"revision"),
    ("altered_source",{"source_sha256":"f"*64},"revision"),
    ("post_review_metadata_change",{"job_key":"changed"},"effective"),
    ("unknown_job_key",{"job_key":None},"key"),
    ("wrong_mode",{"mode":"real"},"live"),
]:
    setattr(Checks,"test_policy_"+name,policy_check(change,reason))

def fault_check(fault,reason):
    def test(self):
        self.step()
        self.assertEqual(self.step(fault=fault),"BLOCKED")
        self.assertIn(reason,j.inspect(self.root)["reason"])
        self.assertIsNone(j.inspect(self.root)["receipt"])
    return test

for fault,reason in [("foreign-source","source"),("public","privacy"),("foreign-version","version"),
        ("page","pagination"),("wrong-url","download"),("extra","allowlist"),("error","completed"),
        ("corrupt","digest"),("stale","digest"),("missing","allowlist"),("revoked","revoked"),("rate-limit","rate limited")]:
    setattr(Checks,"test_output_"+fault.replace("-","_"),fault_check(fault,reason))

def crash_check(fault,expected,count):
    def test(self):
        proc=subprocess.run([sys.executable,"-B",str(o.HERE/"journal210.py"),"step",str(self.root),
                            "--fault",fault],capture_output=True)
        self.assertEqual(proc.returncode,7)
        self.assertEqual(self.step(),expected)
        self.assertEqual(self.count(),count)
    return test

for fault,expected,count in [("die-after-push","SUBMITTED",1),("die-before-push","BLOCKED",0)]:
    setattr(Checks,"test_process_"+fault.replace("-","_"),crash_check(fault,expected,count))

if __name__=="__main__":
    unittest.main()
