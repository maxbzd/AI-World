"""Regression uses committed observations of the game, never a generated happy-path fixture."""
import copy, json, unittest
from pathlib import Path
from audit import verify
from oracle import evaluate
class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base=json.loads(Path(__file__).with_name("pilot.json").read_text())
    def case(self):return copy.deepcopy(self.base)
    def test_recording(self):self.assertEqual(verify(self.case()),[])
    def test_inner_scope_reference(self):
        case=self.case();case["shared_save"]["private_handoff"]["source_rows"][1][0]+=1
        with self.assertRaises(ValueError):verify(case)
    def test_self_report_cannot_accept(self):
        case=self.case();case["month_accepted"]=True
        with self.assertRaises(ValueError):verify(case)
    def test_unknown_is_not_zero(self):
        case=self.case();case["observations"]["room_minutes"]["5"]=0
        self.assertIn("time: actor totals",evaluate(case["plan"],case["observations"]))
    def test_bool_is_not_user_choice_integer(self):
        case=self.case();case["observations"]["chat_replies"][0]["accepted"]=1
        self.assertIn("recipient: typed decisions",evaluate(case["plan"],case["observations"]))
    def test_wrong_source_preserving_cost(self):
        case=self.case();refs=case["observations"]["room_refs"];refs["1"],refs["2"]=refs["2"],refs["1"]
        self.assertIn("source: room-to-journal refs",evaluate(case["plan"],case["observations"]))
    def test_stock_sleep_not_attendance(self):
        case=self.case()
        case["plan"]["busy_control"]["intervals"].append(dict(actor=2,seq=63,at=886,minutes=480,intent="sleep",payload_sha256="independent-test"))
        self.assertIn("time: world spans",evaluate(case["plan"],case["observations"]))
    def test_busy_evidence_is_bound_to_control(self):
        case=self.case();case["plan"]["busy_control"]["stock_journal_sha256"]="unrelated"
        with self.assertRaises(ValueError):verify(case)
    def test_missing_control(self):
        case=self.case();case["off_controls"].pop("stock")
        with self.assertRaises(ValueError):verify(case)
    def test_changed_delivery_time_rights(self):
        case=json.loads(Path(__file__).with_name("altered.json").read_text())
        self.assertTrue({"recipient","time","visibility"} <= {s.split(":")[0] for s in verify(case)})
if __name__=="__main__":unittest.main()

