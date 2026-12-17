import unittest,copy,tempfile
from evaluate import *
class OpenDiagnostic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d=Path(__file__).resolve().parent
        cls.z=loadfile(cls.d/'jobs.jsonl',True);cls.a=loadfile(cls.d/'actions.json');cls.pub,cls.key=cases()
    def test_00_red_early_payment(self):
        a=copy.deepcopy(self.a);a['revision']['events'][4]['ok']=True
        with self.assertRaises(ValueError):validate(self.z,a)
    def test_genuine_record(self):validate(self.z,self.a)
    def test_policy_controls(self):
        m=matrix(self.pub,self.key)
        for name,pair in [('always_owner',(36,0)),('never_owner',(0,18)),('explicit_text_rule',(0,0))]:
            x=m[name];self.assertEqual([x['false_business'],x['missed_business']],[{'n':pair[0],'of':36},{'n':pair[1],'of':18}])
        self.assertEqual(m['explicit_text_rule']['by_intent']['unresolved']['correct'],18)
    def test_unknown_duplicate_invalid(self):
        k=self.key[0]['case_id']
        for pred in [[('unknown','keep_or_seek_job')],[(k,'clarify'),(k,'clarify')],[(k,'training')]]:
            with self.assertRaises(ValueError):assess(self.key,pred)
        with self.assertRaises(ValueError):assess(self.key+self.key[:1],[])
    def test_missing_stays_missing(self):
        r=assess(self.key,[]);self.assertEqual(sum(v['missing'] for v in r['by_intent'].values()),72);self.assertEqual(r['missed_business'],{'n':18,'of':18})
    def test_alias_and_time_control(self):
        a=copy.deepcopy(self.a);a['alias'][0]['after']['skill']=120
        with self.assertRaises(ValueError):validate(self.z,a)
        z=copy.deepcopy(self.z);z[0]['alternative_use_same_minutes']['sleep']['alternative_minutes']=360
        with self.assertRaises(ValueError):validate(z,self.a)
    def test_missing_or_repeat_job(self):
        for z in [self.z[:-1],self.z[:-1]+self.z[:1]]:
            with self.assertRaises(ValueError):validate(z,self.a)
    def test_no_money_from_no_work(self):
        z=copy.deepcopy(self.z);z[1]['after']['cash']+=100
        with self.assertRaises(ValueError):validate(z,self.a)
        a=copy.deepcopy(self.a);a['revision']['events'][6]['wallet_effects'][0][1]=0
        with self.assertRaises(ValueError):validate(self.z,a)
    def test_fake_supplier_and_credit(self):
        a=copy.deepcopy(self.a);a['shared_market']['events'][13]['wallet_effects'][-1][0]=9
        with self.assertRaises(ValueError):validate(self.z,a)
        a=copy.deepcopy(self.a);a['duet']['after']['project_entries'].pop()
        with self.assertRaises(ValueError):validate(self.z,a)
    def test_application_is_not_employment(self):
        a=copy.deepcopy(self.a);a['workforce']['employers_after'][1][1]=1
        with self.assertRaises(ValueError):validate(self.z,a)
    def test_slot_and_wage_fixtures(self):
        for mutation in ('duplicate','two','wrong','half'):
            p=control_pack();s=p['one_shift']
            if mutation=='duplicate':s['receipts']*=2
            if mutation=='two':s['workers'].append(2)
            if mutation=='wrong':s['receipts'][0]['worker']=2
            if mutation=='half':s['receipts'][0]['debited']=0
            with self.assertRaises(ValueError):validate_control_pack(p)
        validate_control_pack(control_pack())
    def test_duet_and_cancellation_fixtures(self):
        for fn in [lambda d:d['duet_rights']['shares_basis_points'].update({'4':7000}),lambda d:d['duet_rights']['remix_rights'].pop('1'),lambda d:d['delayed_subscription'].update(notice=False),lambda d:d['delayed_subscription'].update(refund_minor=24000),lambda d:d['delayed_subscription'].update(wallet_net_minor=[0,100])]:
            p=control_pack();fn(p)
            with self.assertRaises(ValueError):validate_control_pack(p)
    def test_open_not_final(self):
        self.assertEqual(len({r['family_id'] for r in self.pub}),9);self.assertEqual(len({r['case_id'] for r in self.pub}),72)
        self.assertEqual(set(r['split'] for r in self.pub),{'dev'})
        self.assertEqual({r['language'] for r in self.pub},{'ru','uk'})
        self.assertTrue(all(set(r)=={'case_id','family_id','variant','language','split','world_ref','observation','allowed_tools'} for r in self.pub))
    def test_bounded_strict_json(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'data'
            for b in [b'{"x":1,"x":2}\n',b'{"x":NaN}\n',b'1e9999\n',b'{}',b' '*2_000_001]:
                p.write_bytes(b)
                with self.assertRaises(ValueError):loadfile(p,True)
if __name__=='__main__':unittest.main()

