import json, pathlib, sqlite3, subprocess, sys, tempfile, unittest
from copy import deepcopy
from audit import buy,setup,snapshot,race,need,Violation,fixture,audit,mutations
from checks import parse,validate,mutants
from scenarios import controls,closure
from suite import coverage
D=pathlib.Path(__file__).resolve().parent
class Test218(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.x=parse((D/'core.json').read_text())
    def test_reference_postings(self):self.assertEqual(audit(fixture())['employee'],6000)
    def test_eight_synthetic_mutations(self):self.assertEqual(len(list(mutations())),8)
    def test_duplicate_keys_and_nan(self):
        for v in ('{"x":1,"x":1}','{"x":NaN}','{"x":Infinity}'):
            with self.subTest(v=v),self.assertRaises(ValueError):parse(v)
    def test_missing_sales_metadata(self):
        x=deepcopy(self.x);x['branches']['firm'].pop(5)
        with self.assertRaisesRegex(Violation,'missing observation'):validate(x)
    def test_unseen_branch(self):
        x=deepcopy(self.x);del x['branches']['loan24']
        with self.assertRaisesRegex(Violation,'missing branch'):validate(x)
    def test_seven_core_mutants(self):self.assertEqual(len(list(mutants(self.x))),7)
    def test_exact_failure_points(self):
        a=validate(self.x)['core_contract_failures'];self.assertEqual([(x['first_event'],x['expected'],x['actual']) for x in a],[('firm:15',12000,12345),('firm:18',2224690,2224691),('same_amount_after_restart:11',12345,24690)])
    def test_full_coverage(self):self.assertEqual([r['check_id'] for r in coverage()],[f'{i}.{j}' for i in (12,13,14) for j in (1,2,3,4)])
    def test_crash_and_race(self):
        with tempfile.TemporaryDirectory() as tmp:self.assertEqual(race(pathlib.Path(tmp)/'test.db')['winners'],1)
    def test_receipt_binds_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=pathlib.Path(tmp)/'test.db';setup(db);self.assertEqual(buy(db,'A','1'),'sold');prev=snapshot(db)
            with self.assertRaisesRegex(Violation,'receipt_owner'):buy(db,'B','1')
            self.assertEqual(prev,snapshot(db))
    def test_loss_not_an_accounting_error(self):
        for cash,debt in [(0,3000),(7,100),(10,10),(13,0),(2**45,2**45-1)]:
            r=closure(cash,debt);self.assertEqual(r['creditor_paid']+r['owner_paid']+r['partner_paid'],cash);self.assertEqual(r['uncovered_claim']+r['creditor_paid'],debt)
    def test_bad_cash(self):
        for v in (True,-1,12.5):
            with self.assertRaises(ValueError):closure(v,0)
    def test_week_delay_and_exit(self):
        x=controls();self.assertEqual(x['rent_and_salary'][2]['after']['rent_receivable'],1200);self.assertEqual(x['insolvent_liquidation']['uncovered_claim'],1500)
    def test_negative_cli(self):
        p=subprocess.run([sys.executable,'-B',str(D/'audit.py'),'negative'],capture_output=True,text=True)
        self.assertEqual((p.returncode,p.stderr.strip()),(2,'sale: postings'))
if __name__=='__main__':unittest.main(verbosity=2)
