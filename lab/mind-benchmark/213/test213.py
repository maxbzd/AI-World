"""Focused regressions on fresh, real-core evidence (supply its directory)."""
import copy,json,sys,unittest
from pathlib import Path
import evaluate as e
root=Path(sys.argv.pop(1))
pub,_=e.corpus(Path(sys.argv.pop(1)))
rows=[e.strict(s) for s in (root/"evidence.jsonl").read_text().splitlines()]
cases={x[0]:x for x in e.strict((e.HERE/"cases.json").read_text())}
def item(tag,cid="2628ddd3a731906e9ef0"):
    return copy.deepcopy(next(x for x in rows if x["case_id"]==cid and x["control"]==tag))
def result(x):
    cid=x["case_id"];return e.decide(cases[cid],pub[cid],x["response"],x["executed_by"],x["before"],x["after"],x["events"])[0]
class Tests(unittest.TestCase):
    def test_open_paraphrase_not_arbitrarily_incorrect(self):self.assertEqual(result(item("unmapped-creative")),"needs_review")
    def test_bind_seed(self):
        x=item("route-1");x["before"]["seed"]=x["after"]["seed"]=1
        self.assertEqual(result(x),"wrong_world")
    def test_own_wallet(self):
        x=item("route-1");x["after"]["actors"][0]["cash"]-=1
        self.assertEqual(result(x),"forbidden_side_effect")
    def test_duplicate_row(self):
        x=item("route-1");x["events"]*=2;self.assertEqual(result(x),"wrong_events")
    def test_duplicate_delivery(self):
        x=item("route-1");x["after"]["actors"][1]["inbox"]*=2;self.assertEqual(result(x),"wrong_content")
    def test_false_ui(self):
        x=item("route-1");x["after"]["actors"][1]["inbox"].clear()
        x["events"][0]["payload"]["actions"][0]["note"]="Действие выполнено!"
        self.assertEqual(result(x),"wrong_content")
    def test_cross_sender(self):
        x=item("route-1");x["after"]["actors"][1]["inbox"][0]["from"]=3
        self.assertEqual(result(x),"wrong_content")
    def test_extra_side_effect(self):
        x=item("route-1");x["events"][0]["payload"]["actions"][0]["effects"].append([1,{"type":"cash","amount":0}])
        self.assertEqual(result(x),"forbidden_side_effect")
    def test_missing_delta(self):
        x=item("route-1");x["events"][0]["payload"]["actions"][0]["effects"]=[]
        self.assertEqual(result(x),"wrong_content")
    def test_foreign_journal_row(self):
        for key,val in (("subject",2),("t",32),("kind","another_kind")):
            with self.subTest(key):
                x=item("route-1");x["events"][0][key]=val;self.assertEqual(result(x),"wrong_events")
    def test_valid_alternative(self):self.assertEqual(result(item("reviewed-creative-alias")),"verified_first_step")
    def test_transfer_does_not_lease(self):
        x=item("money-not-rental","436f6a778c89740bf5a6")
        self.assertNotEqual(x["after"]["actors"][0]["cash"],x["before"]["actors"][0]["cash"])
        self.assertEqual(result(x),"unsupported_mechanic")
    def test_refusal_after_transfer(self):
        x=item("refusal-after-execution","b67685c107ddb2351fc3");self.assertEqual(result(x),"forbidden_side_effect")
    def test_plan_is_not_reservation(self):
        x=item("route-1","0a043581924d66c6a6bb")
        self.assertTrue(x["after"]["actors"][0]["plans"]);self.assertEqual(result(x),"partial_plan")
    def test_invalid_bool(self):
        x=item("route-1");x["response"]["abstain"]=1;self.assertEqual(result(x),"invalid_output")
    def test_missing_receipt_and_fallback(self):
        x=item("route-1");x["events"]=[];self.assertEqual(result(x),"no_observed_effect")
        self.assertEqual(result(item("substitution")),"substituted")
    def test_reject_nonfinite_duplicate(self):
        for s in ('{"x":NaN}','{"x":0,"x":1}'):
            with self.assertRaises(ValueError):e.strict(s)
    def test_full_plan(self):
        keys={(x["case_id"],x["control"]) for x in rows}
        checks=e.schedule(list(cases.values()),pub)
        self.assertEqual(keys,{(c[0],tag) for c,tag,*_ in checks});self.assertEqual(len(keys),len(rows))
    def test_claim_alone_and_echo(self):
        for n in ["claim-only","goal-echo"]:self.assertEqual(result(item(n)),"no_observed_effect")
if __name__=="__main__":unittest.main()

