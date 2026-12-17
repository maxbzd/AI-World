import copy,tempfile,unittest
from pathlib import Path
from controls import *
from trace import *
def idx():return {c["id"]:c for c in fixtures()}
def proposal(k):return idx()[k]["proposal"]
class Structure(unittest.TestCase):
    def test_cyclic(self):
        with self.assertRaisesRegex(Rejected,"cycle"):checked(proposal("cycle"))
    def test_unknown(self):
        with self.assertRaisesRegex(Rejected,"unsupported"):checked(proposal("missing"))
    def test_wallet_owner(self):
        with self.assertRaisesRegex(Rejected,"not_wallet_owner"):checked(proposal("own-wallet"))
    def test_consent_gate(self):
        with self.assertRaisesRegex(Rejected,"missing_consent_gate"):checked(proposal("incomplete-ownership"))
    def test_unbound_invitation(self):
        p=proposal("joint");p["steps"][2]["args"]["invite"]="a"
        with self.assertRaisesRegex(Rejected,"unbound_invite"):checked(p)
    def test_peer_cannot_be_forged(self):
        p=proposal("joint");p["steps"][2]["args"]["accept"]=True
        with self.assertRaisesRegex(Rejected,"fields"):checked(p)
    def test_no_side_effect_quiet(self):
        p=proposal("quiet");p["steps"]=proposal("short")["steps"]
        with self.assertRaisesRegex(Rejected,"stop_conflict"):checked(p)
    def test_bounded(self):
        p=proposal("short");p["steps"]*=33
        with self.assertRaisesRegex(Rejected,"node_bound"):checked(p)
    def test_dup(self):
        p=proposal("short");p["steps"]*=2
        with self.assertRaisesRegex(Rejected,"duplicate_node"):checked(p)
    def test_unknown_dep(self):
        p=proposal("short");p["steps"][0]["after"]=["absent"]
        with self.assertRaisesRegex(Rejected,"unknown_dependency"):checked(p)
    def test_not_bool_int(self):
        p=proposal("known-expense");p["steps"][0]["args"]["amount_minor"]=True
        with self.assertRaisesRegex(Rejected,"integer"):checked(p)
    def test_control_text_not_code(self):
        p=proposal("short");p["goal"]="print('not executable')";self.assertEqual(checked(p)[0]["op"],"message")
    def test_duplicate_json(self):
        with self.assertRaisesRegex(ValueError,"duplicate_key"):strict('{"a":0,"a":1}')
    def test_nonfinite(self):
        with self.assertRaisesRegex(ValueError,"bad_number"):strict('{"a":NaN}')
    def test_overflow_float(self):
        with self.assertRaisesRegex(ValueError,"bad_number"):strict('{"n":1e999}')
    def test_rename(self):
        f=lambda k:structure(checked(proposal(k)))
        self.assertEqual(f("night-note"),f("rename"));self.assertEqual(f("night-note"),f("route-alt"))
        self.assertNotEqual(f("outreach"),f("two-questions"))
    def test_changing_dependency_not_presentation_order(self):
        p=proposal("parallel-and-join");a=structure(checked(p));p["steps"].reverse()
        self.assertEqual(a,structure(checked(p)));p["steps"][0]["after"].pop()
        self.assertNotEqual(a,structure(checked(p)))
    def test_fact_sensitive_rule(self):
        f={"late_finish":True,"bus_still_running":False,"priority":"coordinate"}
        a=choose(f);b=choose(dict(f,bus_still_running=True));q=choose(dict(f,priority="rest"))
        self.assertNotEqual(a[0],b[0]);self.assertNotEqual(a[1],b[1]);self.assertEqual(q[2],"quiet")
    def test_bounds_on_external_context(self):
        with tempfile.TemporaryDirectory() as d:
            c=idx()["short"];c["context"]["minutes"]=-1
            with self.assertRaisesRegex(Rejected,"integer"):record(None,None,Path(d),c,22)
    def test_no_replay_existing_db(self):
        with tempfile.TemporaryDirectory() as d:
            c=idx()["short"];path=Path(d)/"short.sqlite";path.write_bytes(b"unchanged")
            with self.assertRaisesRegex(Rejected,"existing_world"):record(None,None,Path(d),c,22)
            self.assertEqual(path.read_bytes(),b"unchanged")
    def test_external_id_not_a_path(self):
        with tempfile.TemporaryDirectory() as d:
            c=idx()["short"];c["id"]="../other"
            with self.assertRaisesRegex(Rejected,"id"):record(None,None,Path(d),c,22)
class Oracle(unittest.TestCase):
    def setUp(self):
        self.p=dict(kind="message",to=2,text="Смена в 9")
        self.b=dict(seed=5,clock=0,projects=[],actors=[dict(id=i,cash=50,inbox=[],plans=[]) for i in [1,2,3]])
        self.a=copy.deepcopy(self.b);self.a["actors"][1]["inbox"]=[{"from":1,"at":0,"text":"Смена в 9"}]
        self.event=dict(type="action_resolved",intent="open-220-control",id=1,actions=[dict(primitive=self.p,ok=True,minutes=3)])
    def check(self):return prove(self.b,self.a,1,self.p,(6,0,"action_resolved",1,canonical(self.event)))
    def test_ok(self):self.assertEqual(self.check()[0],"confirmed")
    def test_writing_to_other_world(self):
        self.a["seed"]=6
        with self.assertRaisesRegex(Rejected,"world_binding"):self.check()
    def test_no_delivery(self):
        self.a["actors"][1]["inbox"]=[]
        with self.assertRaisesRegex(Rejected,"delivery"):self.check()
    def test_extra_recipient(self):
        self.a["actors"][2]["inbox"]=self.a["actors"][1]["inbox"]
        with self.assertRaisesRegex(Rejected,"unexpected_delivery"):self.check()
    def test_other_persons_cash(self):
        self.a["actors"][2]["cash"]-=1
        with self.assertRaisesRegex(Rejected,"wallet_delta"):self.check()
    def test_action_label(self):
        self.event["actions"][0]["primitive"]={"kind":"plan"}
        with self.assertRaisesRegex(Rejected,"wrong_primitive"):self.check()
    def test_false_rejection(self):
        self.event["actions"][0]["ok"]=False
        with self.assertRaisesRegex(Rejected,"rejected_side_effect"):self.check()
    def test_malformed_success_flag(self):
        self.event["actions"][0]["ok"]="yes"
        with self.assertRaisesRegex(Rejected,"event_types"):self.check()
if __name__=="__main__":unittest.main(verbosity=1)
