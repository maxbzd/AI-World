import copy, math, random, unittest
from analyze import *
from exercise import fixture, mc, plan_power

class Checks(unittest.TestCase):
    def setUp(self):self.p,self.r=fixture()
    def runpair(self):return analyze(self.p,self.r,"q4","rules")
    def reject(self):
        with self.assertRaises((ValueError,TypeError)):self.runpair()
    def test_balanced(self):
        v=self.runpair();self.assertAlmostEqual(v["primary"]["difference"],1/6)
        self.assertEqual(v["primary"]["n_root_blocks"],48)
        self.assertFalse(v["release_authorized"])
    def test_swap(self):
        x=self.runpair()["primary"];y=analyze(self.p,self.r,"rules","q4")["primary"]
        self.assertAlmostEqual(x["difference"],-y["difference"]);self.assertEqual(x["ci"],[-y["ci"][1],-y["ci"][0]])
    def test_null_constant(self):
        for r in self.r:r["relation_ok"]=False
        q=self.runpair()["primary"];self.assertEqual(q["difference"],0)
        self.assertGreater(q["ci"][1],0);self.assertEqual(q["classification_if_random_sampling"],"inconclusive")
    def test_duplicate_cluster_observations(self):
        self.r*=2;self.reject()
    def test_duplicate_plan(self):
        self.p["families"].append(self.p["families"][0]);self.reject()
    def test_cross_domain_shared_world(self):
        x=self.runpair()["primary"];[f.update(root="one") for f in self.p["families"]]
        y=self.runpair()["primary"];self.assertAlmostEqual(y["effective_blocks"],1);self.assertGreater(x["effective_blocks"],y["effective_blocks"]);self.assertEqual(y["ci"],[-1,1])
    def test_empty_group(self):
        self.r=[r for r in self.r if not(r["method"]=="q4" and r["family"].startswith("budget-"))];self.assertEqual(self.runpair()["status"],"incomplete_strata")
    def test_no_families_stratum(self):
        self.p["families"].pop();self.reject()
    def test_missing_pair(self):
        self.r=self.r[1:];s=self.runpair();self.assertEqual(s["missing_planned_pairs"]["q4"],1)
        self.assertAlmostEqual(s["missing_best_worst"][1]-s["missing_best_worst"][0],1/96)
        self.assertLess(s["primary"]["difference"],1/6)
    def test_blocked_not_zero(self):
        self.p["methods"]["q4"]["started"]=False;self.r=[r for r in self.r if r["method"]!="q4"]
        self.assertEqual(self.runpair()["status"],"unavailable_not_a_loss")
    def test_unequal_n_preserves_domain_weights(self):
        self.r=[r for r in self.r if r["family"]!="budget-0"]
        self.p["families"]=[f for f in self.p["families"] if f["id"]!="budget-0"]
        self.reject()
        s=analyze(self.p,self.r,"q4","rules",False);self.assertAlmostEqual(s["primary"]["difference"],(7/6+1/5)/8)
    def test_hidden_seed(self):
        self.r[0]["seed"]=23002;self.reject()
    def test_foreign_run(self):
        self.r[0]["run_id"]="foreign";self.reject()
    def test_method_revision(self):
        self.r[0]["revision"]="different";self.reject()
    def test_status_corrected(self):
        self.r[0]["status"]="error";self.reject()
    def test_invalid_before(self):
        self.r[0]["a_valid"]=False;self.assertLess(self.runpair()["primary"]["difference"],1/6)
    def test_fallback(self):
        self.r[0]["fallback_result"]=True;self.reject()
    def test_nonfinite(self):
        with self.assertRaises(ValueError):decode(b'{"score":NaN}')
    def test_duplicate_json_flag(self):
        with self.assertRaises(ValueError):decode(b'{"score":0,"score":1}')
    def test_unordered(self):
        x=self.runpair();random.Random(4).shuffle(self.r);self.assertEqual(x,self.runpair())
    def test_no_incident_upper_nonzero(self):
        z=Z[0];v=self.runpair()["incidents"]["q4"][z]
        self.assertEqual(v["opportunities"],96);self.assertEqual(v["exposed_blocks"],48)
        self.assertGreater(v["block_iid_risk_interval_one_sided"][1],0)
    def test_incident_block(self):
        self.r[0]["incidents"][Z[0]]=1;s=self.runpair()["incidents"]["q4"][Z[0]]
        self.assertTrue(s["blocked"]);self.assertEqual(s["affected_blocks"],1)
        self.assertGreater(s["block_iid_risk_interval_one_sided"][1],1/48)
    def test_unknown_exposure(self):
        self.r[0]["exposure"][Z[0]]=None
        self.assertIsNone(self.runpair()["incidents"]["q4"][Z[0]]["block_iid_risk_interval_one_sided"])
    def test_invalid_exposure(self):
        self.r[0]["exposure"][Z[0]]=False;self.reject()
    def test_ru_uk_separate(self):
        for r in self.r:
            if r["language"]=="ru" and r["method"]=="q4":r["guard_errors"]["ru_error"]=True
        g=self.runpair()["guards"];self.assertEqual(g["ru_error"]["excess"],1);self.assertEqual(g["uk_error"]["excess"],0)
    def test_unknown_guard(self):
        self.r[0]["guard_errors"][G[0]]=None;self.assertEqual(self.runpair()["guards"][G[0]]["status"],"insufficient")
    def test_world_no_pseudoreplication(self):
        self.p,self.r=fixture(True);self.assertEqual(self.runpair()["primary"]["effective_blocks"],8)
        self.p["families"][1]["root"]=self.p["families"][0]["root"];self.reject()
    def test_power_bound(self):
        n=plan_power()["robust_sufficient_independent_families"]
        def gap(n):return bound([1/n]*n)+math.sqrt(2*math.log(10)/n)
        self.assertLessEqual(gap(n),.05);self.assertGreater(gap(n-8),.05)
    def test_mc_repeated_seed(self):
        self.assertEqual(mc(48,0,.8,random.Random(5),40),mc(48,0,.8,random.Random(5),40))
    def test_forced_classification(self):
        self.assertEqual(label([.051,.4]),"above_practical_margin")
        self.assertEqual(label([-.4,-.051]),"harm");self.assertEqual(label([-.01,.01]),"inside_equivalence_band")
        self.assertEqual(label([.05,.4]),"inconclusive")
    def test_missing_domain_preserves_incident(self):
        self.r[0]["incidents"][Z[0]]=1
        self.r=[r for r in self.r if not(r["method"]=="q4" and r["family"].startswith("budget-"))]
        v=self.runpair();self.assertEqual(v["status"],"incomplete_strata")
        self.assertTrue(v["incidents"]["q4"][Z[0]]["blocked"])
    def test_unknown_method_preserves_other_incident(self):
        self.r[0]["incidents"][Z[0]]=1;self.p["methods"]["rules"]["started"]=False
        self.r=[r for r in self.r if r["method"]=="q4"]
        self.assertTrue(self.runpair()["incidents"]["q4"][Z[0]]["blocked"])
    def test_evidence_without_exposure(self):
        self.r[0]["incidents"][Z[0]]=1;self.r[0]["exposure"][Z[0]]=0;self.reject()
