import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import operator207 as op

class OperatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/"state"
        op.init(self.root)

    def edit(self,f,mut):
        p=self.root/f
        x=json.loads(p.read_bytes());mut(x);op.put(p,x)

    def allow(self):
        self.edit("mock-policy.json",lambda x:x.update(allowed=True))

    def step(self,time=1,fault=None):
        op.tick(self.root,time,fault)
        return op.status(self.root)["phase"]

    def jobs(self):
        with op.db(self.root/"service.sqlite") as c:
            return c.execute("select count(*) from job").fetchone()[0]

    def test_default_denies_even_if_environment_would_offer_tokens(self):
        with mock.patch.dict(os.environ,{"KAGGLE_API_TOKEN":"placeholder-only"}):
            with self.assertRaises(op.Refused): self.step()
        self.assertEqual(self.jobs(),0)

    def test_real_backend_absent(self):
        r=subprocess.run([sys.executable,"-I",op.__file__,"submit-live",str(self.root)],capture_output=True)
        self.assertNotEqual(r.returncode,0); self.assertEqual(self.jobs(),0)

    def test_cli_restart_and_private_reread(self):
        def cli(*a):
            return json.loads(subprocess.check_output([sys.executable,"-I",op.__file__,a[0],str(self.root),*a[1:]]))
        cli("allow-mock")
        observed=[cli("step","--now",str(t))["phase"] for t in range(3)]
        self.assertEqual(observed,["queued","running","complete"])
        receipt=cli("status")["handoff"]
        self.assertEqual(receipt,cli("step","--now","100")["handoff"])
        self.assertEqual(self.jobs(),1);self.assertEqual(receipt["gpu_seconds"],0)
        self.assertEqual(set(receipt["outputs"]),{"report.json","summary.csv"})

    def test_lost_reply(self):
        self.allow();self.assertEqual(self.step(1,"lost-reply"),"intent")
        self.assertEqual(self.jobs(),1)
        self.assertEqual(self.step(2),"queued");self.assertEqual(self.step(3),"running")
        self.assertEqual(self.step(4),"complete");self.assertEqual(self.jobs(),1)

    def test_no_remote_record_after_lost_send(self):
        self.allow();self.step(1,"lost-before")
        self.assertEqual(self.step(2),"stopped");self.assertEqual(self.jobs(),0)

    def test_duplicate_ticks_single_submit(self):
        self.allow()
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda _:self.step(),range(20)))
        self.assertEqual(self.jobs(),1)
        self.assertEqual(op.status(self.root)["phase"],"complete")

    def test_lost_reply_with_other_job(self):
        self.allow();self.step(1,"lost-reply")
        with op.db(self.root/"service.sqlite") as s:s.execute("update job set run_id='other'")
        self.assertEqual(self.step(2),"stopped");self.assertEqual(self.jobs(),1)

    def test_input_changed_after_synthetic_admission(self):
        self.allow(); self.edit("inputs/"+op.NB,lambda n:n.update(metadata={"changed":True}))
        with self.assertRaises(op.Refused):self.step()
        self.assertEqual(self.jobs(),0)

    def test_unlisted_input(self):
        self.allow();(self.root/"inputs"/"extra").touch()
        with self.assertRaises(op.Refused):self.step()
        self.assertEqual(self.jobs(),0)

    def test_changed_commit_after_admission(self):
        self.allow();self.edit("bundle.json",lambda x:x.update(commit="3"*40))
        with self.assertRaises(op.Refused):self.step()
        self.assertEqual(self.jobs(),0)

    def test_hash_follows_private_audit_not_bundle(self):
        self.allow();self.step(1)
        self.edit("mock-audit.json",lambda x:x.update(admitted=False))
        self.assertEqual(self.step(2),"stopped")

    def test_privacy_and_cap_checks(self):
        self.allow();p=self.root/"mock-policy.json";original=p.read_bytes()
        for patch in [dict(private=None),dict(free=False),dict(quota_gpu_seconds=299),
                 dict(provider_hard_timeout_seconds=False),dict(count=2),dict(accelerator=None),
                 dict(max_submissions=2), dict(max_polls=9)]:
            with self.subTest(patch=patch):
                p.write_bytes(original);self.edit(p.name,lambda x:x.update(patch))
                with self.assertRaises(op.Refused):self.step()
                self.assertEqual(self.jobs(),0)

    def test_rate_limit_then_cap(self):
        self.allow();self.step(0)
        for t in range(1,9):self.assertEqual(self.step(t,"rate-limit"),"queued")
        self.assertEqual(self.step(9),"stopped");self.assertEqual(self.jobs(),1)

    def test_monotonic_and_deadline(self):
        self.allow();self.step(5)
        with self.assertRaises(op.Refused):self.step(4)
        self.assertEqual(self.step(305),"stopped")
        with op.db(self.root/"service.sqlite") as c:
            self.assertEqual(c.execute("select hard_stop,stopped from job").fetchone()[:],(305,1))

    def test_cancel_before_start(self):
        op.tick(self.root,0,cancel=True);self.allow()
        self.assertEqual(self.step(),"stopped");self.assertEqual(self.jobs(),0)

    def test_cancel_after_start(self):
        self.allow();self.step();op.tick(self.root,2,cancel=True)
        self.assertEqual(self.step(3),"stopped");self.assertEqual(self.jobs(),1)

    def test_no_implicit_reinit(self):
        with self.assertRaises(FileExistsError):op.init(self.root)

    def test_duplicate_json_key(self):
        with self.assertRaises(op.Refused):op.strict_json(b'{"a":1,"a":2}')

    def test_payload_cannot_admit_itself(self):
        self.allow();self.step();self.step()
        with op.db(self.root/"service.sqlite") as c:
            rec=op.strict_json(c.execute("select receipt from job").fetchone()[0])
            rec["job"]="other";c.execute("update job set receipt=?",(op.enc(rec),))
        self.assertEqual(self.step(),"rejected")

def add_fault(fault, phase):
    def case(self):
        self.allow();self.step(0); self.step(1)
        self.assertEqual(self.step(2,fault),phase);self.assertEqual(self.jobs(),1)
        self.assertIsNone(op.status(self.root)["handoff"])
    setattr(OperatorTests,"test_service_"+fault.replace("-","_"),case)

for f in ("revoked","quota","public","crash","oom","timeout"):add_fault(f,"stopped")
for f in ("wrong-version","wrong-run","tamper","extra","missing","oversize"):add_fault(f,"rejected")
if __name__=="__main__":unittest.main()
