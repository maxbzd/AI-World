import copy, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from inputs import HERE, prepare, read, digest
from policy import choose
from run import trial, receive, record, validate, series, config, summarize

class Boundaries(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.rows,cls.summary=series(); cls.E,cls.starts,cls.anchor=prepare()
    def reject(self,fn,why):
        rows=copy.deepcopy(self.rows);fn(rows)
        with self.assertRaisesRegex(ValueError,why):validate(rows)
    def test_all_planned(self):
        self.assertEqual(len(self.rows),576);self.assertEqual(len(self.summary),24)
    def test_missing_failed(self):
        self.reject(lambda rs:rs.pop(next(i for i,x in enumerate(rs) if not x["buyers"])),"generation")
    def test_duplicate(self): self.reject(lambda rs:rs.append(rs[0]),"duplicate")
    def test_no_stock(self):self.reject(lambda rs:rs[0].update(stock_left=2),"ledger")
    def test_double_payment(self):
        def bad(rs):
            e=next(r["events"] for r in rs if r["buyers"]==2);e[1]["receipt"]=e[0]["receipt"]
        self.reject(bad,"ledger")
    def test_future(self):
        self.reject(lambda rs:next(r for r in rs if r["change"]=="new-law" and r["g"]==1)["events"][0].update(input="future"),"earlier")
    def test_label_not_adaptation(self):
        self.reject(lambda rs:rs[0].update(adaptation=True),"adaptation")
    def test_missing_root(self):
        self.reject(lambda rs:next(r for r in rs if r["new_note"])["new_note"].update(parent="invented"),"proof")
    def test_unpaid_claim(self):
        self.reject(lambda rs:next(r for r in rs if r["buyers"]==0).update(skill_origin="independent"),"empty origin")
    def test_no_side_channel(self):
        with self.assertRaisesRegex(ValueError,"unexpected input"):choose("repair",dict(slots=["a","b"],hint=None,last=None,draw=0,truth="secret"))
    def test_aliases(self):
        for s in ("repair","copy","blind"):
            for h in (0,1,None):
                self.assertEqual(choose(s,dict(slots=["a","b"],hint=h,last=None,draw=1)),
                                 choose(s,dict(slots=["x","y"],hint=h,last=None,draw=1)))
    def test_record_scope(self):
        n=record("w",1,1,0,None,"receipt",2);reg={n["id"]:dict(n)}
        self.assertEqual(receive(n,reg,"w",2,2),0)
        for args in [("v",2,2),("w",3,2),("w",2,3)]:
            with self.subTest(args=args), self.assertRaisesRegex(ValueError,"scope/time"):receive(n,reg,*args)
    def test_changed_note(self):
        n=record("w",1,1,0,None,"receipt",2);reg={n["id"]:dict(n)};n["route"]=1
        with self.assertRaisesRegex(ValueError,"tampered"):receive(n,reg,"w",2,2)
    def test_placebo(self):
        n=record("w",1,1,0,None,"receipt",2,"unrelated")
        self.assertIsNone(receive(n,{n["id"]:n},"w",2,2))
    def test_rng_not_arm_keyed(self):
        for r in self.summary:
            if r["policy"]=="blind":self.assertEqual(r["totals"]["units_delta"],0);self.assertEqual(r["totals"]["chain"],0)
    def test_failure_not_filtered(self):
        self.assertTrue(any(r["ceiling"]==0 and r["buyers"]==0 for r in self.rows))
        self.assertTrue(any(r["ceiling"] and not r["buyers"] for r in self.rows))
    def test_rediscovery_counted(self):
        self.assertTrue(any(r["arm"]=="none" and r["g"]==3 and r["skill_origin"]=="independent" for r in self.rows))
    def test_no_creator_state_after_departure(self):
        self.assertTrue(all(r["actor"]==r["g"] and r["skill_origin"]!="personal" for r in self.rows if r["arm"]!="retained"))
    def test_ceiling_and_perturbation(self):
        for _,base in self.starts:
            due,a,b=config(self.E,base); self.assertNotEqual((a[due-1],a[due+2]),(b[due-1],b[due+2]))
    def test_pinned_input_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"221";f.mkdir();(f/"public221.py").write_text("# not the pin")
            with self.assertRaisesRegex(ValueError,"input mismatch"):read(Path(d),"221/public221.py")
    def test_world_reopen(self):
        a=trial(self.E,self.starts[0],self.anchor,"repair","traces","rename")
        self.assertEqual(json.loads(json.dumps(a)),trial(self.E,self.starts[0],self.anchor,"repair","traces","rename"))
    def test_changed_world_in_ledger(self):
        self.reject(lambda rs:rs[0].update(materials="free extra stock"),"resources|start changed")
    def test_no_rewrite(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"lineage.jsonl";f.write_text("old evidence")
            proc=subprocess.run([sys.executable,"-B",str(HERE/"run.py"),"make",d],capture_output=True)
            self.assertEqual(proc.returncode,2);self.assertEqual(f.read_text(),"old evidence")
