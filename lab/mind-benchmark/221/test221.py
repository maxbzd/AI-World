import copy
import unittest
from lab221 import (Session,world,solvable,canonical,decode,artifact,replay,LAWS,BUDGET,packed)
from public221 import action,possibilities

class LabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worlds,cls.logs=artifact()
    def fixture(self,n=0): return copy.deepcopy(self.logs[n]["events"])
    def before(self,op,index=0):
        s=Session(index)
        for r in self.fixture(index):
            if r["cmd"]["op"]==op: return s,r["cmd"]
            s.apply(r["cmd"])
        self.fail("no stage "+op)
    def reject(self,s,cmd,why):
        state=packed([s.view(),s.events])
        with self.assertRaisesRegex(ValueError,why):s.apply(cmd)
        self.assertEqual(state,packed([s.view(),s.events]))
    def test_all_laws(self):
        self.assertEqual(set(world(i)[1] for i in range(16)),set(LAWS))
        self.assertEqual(len({r["spec"]["world_id"] for r in self.worlds}),17)
    def test_hidden(self):
        spec,truth=world(1)
        for other in LAWS:
            self.assertEqual(Session.from_spec(spec,oracle_law=other).view(),Session(1).view())
        s=Session(1);v=s.view();v["world"]["stock"]=666;self.assertEqual(s.stock,2)
    def test_renaming_does_not_change_evidence(self):
        spec,truth=world(0);spec["resource"]="a completely new word";spec["slots"]=["green","gray"]
        fork=Session.from_spec(spec,oracle_law=truth)
        for row in self.fixture():
            proposed=action(fork.view())
            self.assertEqual(row["cmd"],proposed)
            self.assertEqual(fork.apply(proposed)["receipt"],row["receipt"])
    def test_world_schema_rejects_truth_in_observation(self):
        s,law=world(0);s["generator_params"]=law
        with self.assertRaisesRegex(ValueError,"fields"):Session.from_spec(s,oracle_law=law)
    def test_invalid_budget(self):
        s,law=world(0);s["research_credits"]=20.0
        with self.assertRaisesRegex(ValueError,"budget"):Session.from_spec(s,oracle_law=law)
    def test_typed_clock(self):
        s,law=world(0); s["due_age"]=True
        with self.assertRaisesRegex(ValueError,"clock"):Session.from_spec(s,oracle_law=law)
    def test_need_idea(self):
        s,cmd=self.before("forecast"); self.reject(Session(0),cmd,"prior idea")
    def test_no_disclosure_before_observation(self):
        s,cmd=self.before("forecast");out=s.apply(cmd)
        self.assertNotIn("seen",out["receipt"]);self.assertEqual(s.readings,[])
        self.assertIsNotNone(s.view()["pending"]);self.assertEqual(s.spent,1)
    def test_stale_read(self):
        s,cmd=self.before("read");self.reject(s,dict(cmd,ticket=cmd["ticket"]+1),"stale")
        self.reject(s,dict(cmd,ticket=True),"stale")
    def test_no_retroactive_forecast(self):
        s,_=self.before("read"); self.reject(s,{"op":"propose","law":LAWS[0],"lab":s.lead},"pending")
    def test_future_evidence(self):
        s,cmd=self.before("forecast");self.reject(s,dict(cmd,seen=1),"fields")
    def test_invalid_cell(self):
        s,cmd=self.before("forecast");self.reject(s,dict(cmd,cell=True),"bad cell")
        self.reject(s,dict(cmd,cell=-1),"bad cell")
    def test_no_unattributed_forecast(self):
        s,cmd=self.before("forecast"); self.reject(s,dict(cmd,lot="external"),"unattributed")
    def test_no_forged_root(self):
        s,cmd=self.before("forecast");self.reject(s,dict(cmd,root="my-lot"),"fields")
    def test_redeem_once(self):
        s,cmd=self.before("read");s.apply(cmd);self.reject(s,cmd,"pending/absent")
    def test_negative_knowledge_retained(self):
        hits=0
        for n in range(17):
            s,cmd=self.before("handoff",n); archive=copy.deepcopy(s.readings);spent=s.spent
            s.apply(cmd); self.assertEqual(s.readings,archive); self.assertEqual(s.spent,spent)
            if not archive[0]["correct"]:
                hits+=1;self.assertNotIn(archive[0]["law"],possibilities(s.readings))
        self.assertGreater(hits,0)
    def test_no_publication_from_hunch(self):
        s=Session(0);self.reject(s,{"op":"publish","title":"announcement","law":world(0)[1]},"not identified")
    def test_copied_source_with_extra_genuine_trial(self):
        s=Session(0)
        while True:
            cmd=action(s.view())
            if cmd["op"]=="propose" and cmd["lab"]=="witness":break
            s.apply(cmd)
        prior=next(r["cmd"] for r in reversed(s.events) if r["cmd"]["op"]=="forecast")
        s.apply(dict(prior,lot="survey-5"));s.apply(action(s.view()))
        s.apply(cmd);q=action(s.view());s.apply(dict(q,lot="photocopy"));s.apply(action(s.view()))
        self.reject(s,{"op":"publish","law":q["law"],"title":"third account"},"independent")
    def test_no_replication_by_duplicate_sample(self):
        s,cmd=self.before("forecast");s.apply(cmd);s.apply(action(s.view()))
        self.reject(s,cmd,"spent sample")
    def test_reference_model_refutes(self):
        self.assertEqual(sum(r["refuted"] for r in self.worlds),32)
        for n in range(17):
            journal=self.fixture(n); 
            for row in journal:
                if row["cmd"]["op"]=="read":
                    receipt=row["receipt"]
                    self.assertLessEqual(receipt["after"],receipt["before"])
                    if receipt["refuted"]:self.assertLess(receipt["after"],receipt["before"])
    def test_novelty_not_label(self):
        self.assertEqual(canonical("100110"),canonical("110100"))
        s,cmd=self.before("publish",0);before=s.apply(cmd)["receipt"]
        t,_=self.before("publish",0);after=t.apply(dict(cmd,title="NEW DISCOVERY"))["receipt"]
        self.assertEqual(before["equivalent"],after["equivalent"]);self.assertEqual(before["novel_to_catalog"],after["novel_to_catalog"])
    def test_publication_not_prototype(self):
        s,cmd=self.before("publish",0);s.apply(cmd)
        self.assertIsNone(s.prototype);self.assertFalse(s.delivered);self.assertEqual(s.stock,2)
        self.reject(s,{"op":"use","firm":"courier-coop"},"no available")
    def test_working_but_late_not_built(self):
        s,_=self.before("build",0);bad=next(i for i in range(6) if i%3+1!=s.spec["due_age"])
        self.reject(s,{"op":"build","cell":bad},"nonworking")
    def test_cannot_self_adopt(self):
        s,cmd=self.before("use",0);self.reject(s,dict(cmd,firm=s.lead),"outside user")
        self.assertEqual(s.stock,1)
    def test_no_false_delivery(self):
        s,_=self.before("publish",16);self.reject(s,{"op":"stop","reason":"delivered"},"unsupported")
        self.assertFalse(self.worlds[16]["outside_delivery"]);self.assertEqual(self.worlds[16]["stock_left"],2)
    def test_double_delivery(self):
        s,cmd=self.before("use",0);s.apply(cmd);self.reject(s,cmd,"no available")
    def test_all_routes(self):
        for i,r in enumerate(self.worlds):
            spec,law=world(i);d=spec["due_age"]-1; expected=law[d]=="1" or law[3+d]=="1"
            self.assertEqual(solvable(spec,law)["delivery_possible"],expected)
            self.assertEqual(r["outside_delivery"],expected);self.assertLessEqual(r["spent"],BUDGET)
            self.assertEqual(r["stock_left"],0 if expected else 2)
    def test_restore_at_each_boundary(self):
        trace=self.fixture();full=replay(0,trace,True)
        for k in range(len(trace)+1):
            s=replay(0,trace[:k])
            for row in trace[k:]:self.assertEqual(s.apply(row["cmd"]),row)
            self.assertEqual(s.view(),full.view())
    def test_tampered_observation(self):
        log=self.fixture();next(row for row in log if row["cmd"]["op"]=="read")["receipt"]["seen"]^=1
        with self.assertRaisesRegex(ValueError,"mismatch"):replay(0,log)
    def test_cross_world_log(self):
        with self.assertRaisesRegex(ValueError,"mismatch"):replay(1,self.fixture())
    def test_truncated_final(self):
        with self.assertRaisesRegex(ValueError,"truncated final"):replay(0,self.fixture()[:-1],True)
    def test_json_boundary(self):
        for s in ('{"op":"use","op":"stop"}','{"n":NaN}','{"n":1e999}'):
            with self.assertRaises(ValueError):decode(s)
if __name__=="__main__": unittest.main()

