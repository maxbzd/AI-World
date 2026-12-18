"""Check actual evidence; each intentionally wrong ledger must fail for the specified reason."""
import copy,json,unittest
from verify import HERE,validate

class Evidence(unittest.TestCase):
    def setUp(self):
        self.r=json.loads((HERE/'evidence.json').read_text())
    def test_positive(self): validate(self.r)
    def test_bad_controls(self):
        variants=[("direct fee",lambda r:r["direct"].update(buyer_seller_delta=[-12345,12000])),
            ("sale legs",lambda r:r["market"][0]["paid"].__setitem__(1,r["market"][0]["paid"][1]+1)),
            ("refund balances",lambda r:r["market"][0]["after"].__setitem__(2,r["market"][0]["after"][2]+345)),
            ("duplicate/missing receipt",lambda r:r["market"][0]["payment_rows"].append(r["market"][0]["refund"])),
            ("recovery/stock",lambda r:r["market"][0].update(final_stock=2)),
            ("controls",lambda r:r["market"][0].update(precommit_rollback=False)),
            ("event lineage",lambda r:r["market"][0].update(order=r["market"][0]["payment"])),
            ("invalid balance",lambda r:r["market"][0]["after"].__setitem__(1,True)),
            ("seed set",lambda r:r["market"].pop())]
        for reason,change in variants:
            with self.subTest(reason=reason):
                value=copy.deepcopy(self.r);change(value)
                with self.assertRaisesRegex(ValueError,reason):validate(value)
if __name__=="__main__":unittest.main(verbosity=2)
