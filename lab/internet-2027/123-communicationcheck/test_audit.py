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
    def test_missing_shared_save_calendar_probe(self):
        case=self.case();case["shared_save"].pop("calendar_view")
        with self.assertRaisesRegex(ValueError,"missing or incomplete"):verify(case)
    def test_shared_save_success_substitution_rejected(self):
        case=self.case();case["shared_save"]["calendar_view"]={"returncode":0,"stderr":""}
        with self.assertRaisesRegex(ValueError,"did not record an application refusal"):verify(case)
    def test_shared_save_signal_is_not_an_application_refusal(self):
        case=self.case();case["shared_save"]["calendar_view"]["returncode"]=-9
        with self.assertRaisesRegex(ValueError,"did not record an application refusal"):verify(case)
    def test_shared_save_diagnostic_required(self):
        case=self.case();case["shared_save"]["calendar_view"]["stderr"]=" "
        with self.assertRaisesRegex(ValueError,"has no diagnostic"):verify(case)
    def test_shared_save_changed_diagnostic_rejected_for_pinned_binaries(self):
        case=self.case();case["shared_save"]["calendar_view"]["stderr"]="different build diagnostic"
        with self.assertRaisesRegex(ValueError,"differs from the pinned capture"):verify(case)
        with self.assertRaisesRegex(ValueError,"differs from the pinned capture"):verify(case,compare_binary_hashes=False)
    def test_rebuilt_binary_can_format_refusal_differently(self):
        case=self.case();case["executables_sha256"]["calendar"]="f"*64
        case["shared_save"]["calendar_view"]["stderr"]="different build diagnostic"
        self.assertEqual(verify(case,compare_binary_hashes=False),[])
    def test_repeated_reply_rejected_in_normal_and_mutation_replays(self):
        from oracle import mutations
        for name in ("pilot","altered"):
            with self.subTest(name=name):
                case=json.loads(Path(__file__).with_name(name+".json").read_text())
                for reply in case["observations"]["chat_replies"]:reply["reply_ref"]=99
                self.assertIn("source: reply lineage",evaluate(case["plan"],case["observations"]))
                case["failures"]=evaluate(case["plan"],case["observations"])
                case["mutations"]=mutations(case["plan"],case["observations"])
                with self.assertRaisesRegex(ValueError,"source: reply lineage"):verify(case)
    def test_reply_cannot_also_be_an_invitation(self):
        case=self.case();items=case["observations"]["chat_replies"];items[0]["reply_ref"]=items[-1]["invitation_ref"]
        with self.assertRaisesRegex(ValueError,"source: reply lineage"):verify(case)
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

