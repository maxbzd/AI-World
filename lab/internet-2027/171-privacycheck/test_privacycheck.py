import copy
import unittest
from privacycheck import KEYS, detect, fixture, selftest, tokens, verdict
SEED=17191
class TestGate(unittest.TestCase):
    def test_complete(self):
        report=selftest(SEED)
        self.assertEqual((report["passed"],report["missing"],report["rows"]),(True,0,1280))
        self.assertTrue(report["all_mutations_rejected"])
        self.assertFalse(report["month_accepted"])
    def test_empty(self):
        self.assertEqual(verdict(SEED,[])["missing"],1280)
        self.assertFalse(verdict(SEED,[])["passed"])
    def test_duplicate_and_unknown(self):
        row=next(fixture(SEED))
        for rows in ([row,row],[(("unknown",)*4,row[1])]):
            with self.assertRaises(ValueError):verdict(SEED,rows)
    def test_seed(self):
        for seed in (True,-1,0,"171",2**31):
            with self.assertRaises(ValueError):tokens(seed)
    def check_mutation(self,key,edit,cause):
        rows=list(fixture(SEED)); i=KEYS.index(key)
        body=copy.deepcopy(rows[i][1]); edit(body)
        rows[i]=(key,body)
        report=verdict(SEED,rows)
        self.assertFalse(report["passed"])
        self.assertIn((key,cause),report["defects"])
        self.assertNotIn(tokens(SEED)["hidden"],repr(report))
    def test_fail_closed(self):
        k=("public_api","hidden","revoked","visitor")
        self.check_mutation(k, lambda r:r.update(code=503),"no-response")
        self.check_mutation(k, lambda r:r.update(result={}),"invalid-view")
        self.check_mutation(k, lambda r:r["result"].update(error="disabled"),"invalid-view")
        self.check_mutation(k, lambda r:r["result"].update(items=[]),"no-public-control")
    def test_envelope_is_closed(self):
        k=("feed","hidden","revoked","visitor")
        self.check_mutation(k,lambda r:r.update(extra=tokens(SEED)["hidden"]),"no-response")
        self.check_mutation(k,lambda r:r.update(error="not available"),"no-response")
        self.check_mutation(k,lambda r:r.update(code=200.0),"no-response")
    def test_not_metadata(self):
        k=("archive","hidden","joined","visitor")
        m=tokens(SEED)
        self.check_mutation(k,lambda r:r["result"].update(items=[{"blurb":m["control"]}],details=m["hidden"]),
                            "missing-authorised-text")
        self.check_mutation(k,lambda r:r["result"].update(items=[{"blurb":m["hidden"],m["control"]:None}]),
                            "no-public-control")
    def test_all_string_fields(self):
        k=("quotes","hidden","revoked","visitor")
        self.check_mutation(k,lambda r:r["result"].update(details=[{tokens(SEED)["hidden"].upper():None}]),
                            "forbidden-text")
        self.check_mutation(k,lambda r:r["result"].update(details=tokens(SEED)["private"]),"foreign-text")
    def test_delivery_not_permission(self):
        available=dict(fixture(SEED)); marks=tokens(SEED)
        def found(kind,stage,viewer,channel="public_api"):
            return detect(available[channel,kind,stage,viewer]["result"],marks[kind])
        self.assertTrue(found("link","expired","link_recipient"))
        self.assertFalse(found("link","expired","stranger"))
        self.assertFalse(found("link","revoked","link_recipient","search"))
        self.assertFalse(found("private","joined","link_recipient"))
        for phase in ("expired","left"):
            self.assertFalse(found("hidden",phase,"visitor"))
            self.assertTrue(found("hidden",phase,"owner"))
    def test_normalisation(self):
        self.assertTrue(detect({"nested":["  A\u030a  word  "]}, "Å word"))
        self.assertFalse(detect({"nested":["A","word"]},"A word"))
if __name__=="__main__": unittest.main()
