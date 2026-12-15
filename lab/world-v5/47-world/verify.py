"""Functional and failure checks on actual R6 worlds. All files are synthetic."""
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest

from experiment import (Cancelled, DB, MODE, SAMPLE_DAYS, archived, build, closed, connect,
                        experiment, load_run, trace, worker)
from run import Lab


class Runs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bin = build()
        cls.demo = dict(MODE, residents=5, warm=0)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def go(self, cfg, repeat=False):
        r = experiment(self.bin,self.root,cfg,repeat=repeat)
        self.assertEqual(load_run(self.root,r["id"]),r)
        self.assertTrue(r["control"])
        self.assertEqual(len(r["stories"]),3)
        self.assertEqual("replay" in r,repeat)
        self.assertEqual(r["source_sha"],r["files"]["seed"])
        folder = self.root/r["id"]
        self.assertEqual(set(x.name for x in folder.iterdir()),
                         {"seed","a","b","report.json","check.sha256"})
        for lane in ("a","b"):
            path = folder/lane/DB
            self.assertFalse(os.path.samefile(path,folder/"seed"/DB))
            self.assertEqual(len(r[lane]["samples"]),4)
            for d,s in zip(SAMPLE_DAYS,r[lane]["samples"]):
                self.assertEqual(s["minute"],(cfg["warm"]+d)*1440-1)
                self.assertEqual(s["date"],(date(2019,1,1)+timedelta(days=cfg["warm"]+d-1)).isoformat())
                for who,before in r["seed"]["people"].items():
                    row = s["people"][who]
                    self.assertEqual(row["born"],before["born"])
                    self.assertEqual(row["age"],max(0,(s["minute"]-row["born"])//525960))
            with closing(connect(path)) as db:
                # An external-sector payday must not be processed twice.
                duplicate = db.execute("SELECT subject,t FROM events WHERE kind='payday' "
                                       "GROUP BY subject,t HAVING COUNT(*)>1").fetchall()
                self.assertEqual(duplicate,[])
                self.assertEqual(db.execute("SELECT count(*) FROM llm_calls").fetchone(),(0,))
                for who in r["stories"]:
                    examples = r["examples"][lane][str(who)]
                    for sample, note in zip(r[lane]["samples"], examples):
                        if note:
                            self.assertGreater(note["seq"],r["seed"]["seq"])
                            self.assertLessEqual(note["seq"],sample["seq"])
                            self.assertNotEqual(note["movement"],0)
                    facts = trace(path,r["seed"]["seq"],r[lane]["samples"][-1]["seq"],who)
                    self.assertTrue(facts)
                    for fact in facts:
                        kind,subject = db.execute("SELECT kind,subject FROM events WHERE seq=?",
                                                  (fact["seq"],)).fetchone()
                        self.assertTrue(subject==who or kind=="business_monthly")
        return r

    def test_no_laws_and_preemptive_stop(self):
        none = self.go(dict(self.demo,rules=[]),True)
        self.assertEqual(none["a"],none["b"])
        off = self.go(dict(self.demo,rules=[dict(MODE["rules"][1],stop=0)]))
        self.assertEqual(off["a"],off["b"])
        self.assertEqual(off["b"],none["b"])

    def test_early_stop_matches_shorter_run(self):
        law = dict(MODE["rules"][1],cities=[],start=2,days=80,stop=6)
        stopped = self.go(dict(self.demo,rules=[law]),True)
        short = self.go(dict(self.demo,rules=[dict(law,days=5,stop=None)]))
        self.assertEqual(stopped["b"],short["b"])
        self.assertEqual(stopped["b"]["active"],[[2,1,5],[4,1,5],[6,1,5]])
        self.assertEqual(stopped["a"]["samples"][0],stopped["b"]["samples"][0])
        self.assertNotEqual(stopped["a"]["samples"][1]["journal"],stopped["b"]["samples"][1]["journal"])

    def test_positive_turnaround_from_same_fork(self):
        rent,energy,transit = MODE["rules"]
        changes = [dict(rent,amount=-40),dict(energy,amount=5,cities=[]),dict(transit,amount=-50)]
        ordinary = self.go(MODE)
        boost = self.go(dict(MODE,rules=changes),True)
        self.assertEqual(ordinary["seed"],boost["seed"])
        self.assertEqual(ordinary["a"],boost["a"])
        self.assertNotEqual(ordinary["b"]["samples"][1]["journal"],boost["b"]["samples"][1]["journal"])
        self.assertEqual(boost["b"]["active"][-1],[30,2,0])
        print(json.dumps({"boost":boost["b"]["samples"][-1]["stats"],
                          "state":boost["b"]["samples"][-1]["state"]},ensure_ascii=False))

    def test_overlapping_and_last_day(self):
        law = dict(MODE["rules"][1],cities=[],start=90,days=1,amount=10)
        r = self.go(dict(self.demo,rules=[law,law]))
        self.assertEqual(r["a"]["samples"][:3],r["b"]["samples"][:3])
        with closing(connect(self.root/r["id"]/"b"/DB)) as db:
            rows = db.execute("SELECT t,payload FROM events WHERE kind='effects'")
            actual = [(t,x["effects"][0][1]["d"]) for t,blob in rows if (x:=json.loads(blob))["cause"]=="47:ритм"]
            self.assertEqual(actual,[(89*1440,12)]*5)

    def test_bounds_before_seed(self):
        rule = MODE["rules"][0]
        for change in [{"warm":-1},{"warm":91},{"residents":4},{"residents":121},
                       {"seed":2**32},{"rules":[rule]*7},{"rules":[dict(rule,every=2)]},
                       {"rules":[dict(rule,start=90,days=2)]},{"rules":[dict(rule,stop=-1)]},
                       {"rules":[dict(rule,cities=["kyiv"]*2)]},{"rules":[dict(rule,amount=0)]}]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                worker(self.bin,"seed",self.root,dict(self.demo,**change),threading.Event())
            self.assertFalse((self.root/DB).exists())

    def test_archive_damage_and_sidecars(self):
        r = self.go(self.demo)
        folder = self.root/r["id"]
        for target in [folder/"a"/DB, folder/"b"/DB, folder/"seed"/DB, folder/"report.json"]:
            original = target.read_bytes()
            try:
                target.write_bytes(original[:-8])
                with self.assertRaises(ValueError):
                    load_run(self.root,r["id"])
            finally:
                target.write_bytes(original)
        wal = folder/"seed"/(DB+"-wal")
        wal.touch()
        with self.assertRaises(ValueError):
            load_run(self.root,r["id"])
        wal.unlink()
        self.assertEqual(load_run(self.root,r["id"]),r)

    def test_interrupted_sqlite_and_recovery(self):
        # SIGKILL/TerminateProcess once the copy has written frames to its own WAL.
        cfg = dict(MODE)
        shadow = self.root/".pending-crash"
        shadow.mkdir()
        src = shadow/"seed"
        src.mkdir()
        selected = shadow/"b"
        selected.mkdir()
        cancel = threading.Event()
        worker(self.bin,"seed",src,cfg,cancel)
        seal = closed(src/DB)
        shutil.copyfile(src/DB,selected/DB)
        wal = selected/(DB+"-wal")
        with subprocess.Popen([self.bin,"b"],cwd=selected,stdin=subprocess.PIPE,
                              stdout=subprocess.DEVNULL) as process:
            try:
                process.stdin.write(json.dumps(cfg).encode())
                process.stdin.close()
                until = time.monotonic()+30
                while not (wal.exists() and wal.stat().st_size > 64*1024):
                    self.assertIsNone(process.poll(),"worker exited before WAL check")
                    self.assertLess(time.monotonic(),until)
                    time.sleep(.002)
                process.kill()
                self.assertNotEqual(process.wait(timeout=10),0)
            finally:
                if process.poll() is None:
                    process.kill()
        self.assertEqual(closed(src/DB),seal)
        self.assertEqual(archived(self.root),[])
        with self.assertRaises(ValueError):
            closed(selected/DB)
        # Resume only from a clean source, not the interrupted copy.
        recovered = shadow/"retry"
        recovered.mkdir()
        shutil.copyfile(src/DB,recovered/DB)
        retry = worker(self.bin,"b",recovered,cfg,cancel)
        check = self.go(cfg,True)
        self.assertEqual(retry["samples"][-1]["state"],check["b"]["samples"][-1]["state"])
        self.assertEqual(closed(src/DB),seal)
        self.assertEqual(archived(self.root),[check["id"]])

    def test_cancel_not_published_and_previous_result_readable(self):
        previous = self.go(self.demo)
        flag = threading.Event()
        def at_step(label):
            if label.startswith("Б ·"):
                flag.set()
        with self.assertRaises(Cancelled):
            experiment(self.bin,self.root,self.demo,cancel=flag,notify=at_step)
        self.assertEqual(list(self.root.iterdir()),[self.root/previous["id"]])
        self.assertEqual(load_run(self.root,previous["id"]),previous)
        lab = Lab(self.bin,self.root)
        lab.update(busy=True)
        with self.assertRaises(ValueError):
            lab.launch(self.demo)

    def test_held_out_and_load(self):
        if os.environ.get("QUICK"):
            self.skipTest("QUICK: re-run without QUICK to include held-out and 120 residents")
        for seed,n,warm in [(4701,5,0),(4701,24,21),(47101,24,21),(47102,24,21),(47103,24,21),(4701,120,90)]:
            with self.subTest(seed=seed,n=n):
                r = self.go(dict(MODE,seed=seed,residents=n,warm=warm),True)
                records = (self.root/r["id"]).rglob("*")
                size = sum(f.stat().st_size for f in records if f.is_file())
                print(json.dumps(dict(seed=seed,n=n,seconds=r["seconds"],bytes=size,
                                      source=r["source_sha"],pulses=r["b"]["pulses"],
                                      cases=r["stories"],states={k:[(s["state"],s["seq"]) for s in r[k]["samples"]]
                                                               for k in ("a","b")})),flush=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
