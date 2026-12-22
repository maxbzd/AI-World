"""Regression tests on the published, anonymous REAL native observations; no fake successful fixtures."""
import copy
import json
from pathlib import Path
import unittest
from halfyear import Invalid
from story_check import audit, challenge

class RealSourceChecks(unittest.TestCase):
    def data(self,file):
        root=Path(__file__).resolve().parent
        row=json.loads((root/file).read_text())
        return row,json.loads((root/f"primary-{row['seed']}.json").read_text())
    def test_two_distinct_assigned_worlds(self):
        for f in ("assigned.json","holdout.json"):
            s,p=self.data(f)
            self.assertTrue(audit(s,p)["assigned_invitation_correlated"])
            self.assertEqual(20,len(challenge(s,p)))
    def test_real_decline_and_independent_payment(self):
        s,p=self.data("declined.json")
        self.assertTrue(audit(s,p,True)["declined_independent_paid"])
        with self.assertRaises(Invalid):audit(s,p)
        # Relabeling both the public answer and owner correlation cannot change a persisted refusal.
        s["chain"][13]["accepted_invitation"]=True;s["scenario"]="accepted_owner_link"
        with self.assertRaises(Invalid):audit(s,p)
    def test_readback_and_source_must_agree(self):
        s,p=self.data("assigned.json")
        changes=(lambda q:q["native_reads"]["retry"]["reply"].update(event_refs=[]),
                 lambda q:q["native_reads"]["staff"]["after"].update(employer=None),
                 lambda q:q["source"]["settlement_request_seqs"].append(s["payment_seq"]+1),
                 lambda q:q["source"]["select"].update(worker=s["learner"]),
                 lambda q:q["native_reads"]["letter"].update(status="declined"),
                 lambda q:q["source"]["open"].update(request_id="another"))
        for change in changes:
            bad=copy.deepcopy(p);change(bad)
            with self.assertRaises(Invalid):audit(s,bad)
    def test_witness_cannot_come_from_other_world(self):
        s,_=self.data("assigned.json");_,q=self.data("holdout.json")
        with self.assertRaises(Invalid):audit(s,q)
if __name__=="__main__":unittest.main()
