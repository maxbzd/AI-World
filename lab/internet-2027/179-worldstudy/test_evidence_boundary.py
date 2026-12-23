"""Regression cases supplied by independent QA, using independently archived real records."""
import copy,json,tempfile,unittest
from pathlib import Path
from audit import assemble,envelope,authentic
from report import report
D=Path(__file__).with_name("evidence")
def raw(name):return json.loads((D/(name+".json")).read_text())
class EvidenceBoundaryTests(unittest.TestCase):
    def test_relabel_same_triple_as_eleven_new_seeds(self):
        rows=[]
        for s in range(179101,179113):
            for a in "ABC":
                x=raw("179101"+a);x["seed"]=s;rows.append(x)
        with self.assertRaises(ValueError):assemble(rows)
    def test_reopen_clock_counters_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"179303Asplit.json";q=raw(p.stem)
            q["reorders"]+=10;q["beyond_horizon"]+=10;p.write_text(json.dumps(q))
            with self.assertRaises(ValueError):report([D/"179303A.json",p])
    def test_truncated_positive_schema_rejected(self):
        x=raw("179101A");x.update(reorders=0,beyond_horizon=0,earliest_disorder=None)
        x["strict_gate"]={"passed":True,"observer":{"seed":x["seed"],"days":365,"minute":x["minutes"],"counts":{"events":sum(x["event_counts"].values())},"initial_sha256":x["initial"]}}
        with self.assertRaisesRegex(ValueError,"incomplete strict observer"):envelope(x)
    def test_negative_eligibility_cannot_manufacture_live_apps(self):
        x=raw("179101C");x["shelf"]={"live":79,"eligibility":{"counterfeit":80,"another":-1}}
        with self.assertRaises(ValueError):envelope(x)
    def test_invented_story_bounds(self):
        x=raw("179101A");x["story"].update(minute=-100,actor=999999,seq=2)
        with self.assertRaises(ValueError):envelope(x)
    def test_plausible_story_not_from_this_run(self):
        x=raw("179101A");x["story"]["seq"]+=1
        with self.assertRaisesRegex(ValueError,"unmatched archived"):envelope(x)
    def test_wrong_seed_in_holdout(self):
        x=raw("179101A");x["seed"]=179303
        with self.assertRaises(ValueError):envelope(x)
    def test_timing_not_reproducible_but_cannot_be_published_as_original(self):
        x=raw("179101A");x["elapsed_s"]+=1
        envelope(x)
        with self.assertRaisesRegex(ValueError,"timing"):authentic(x,include_time=True)
    def test_all_48_records_match_the_frozen_source(self):
        rows=sorted(D.glob("179*.json"));self.assertEqual(len(rows),48)
        out=report(rows);self.assertEqual((out["measured_years"],out["qualified_years"]),(12,0))
        self.assertTrue(all(r["matched"] for r in out["holdout_reopen"].values()))
if __name__=="__main__":unittest.main()

