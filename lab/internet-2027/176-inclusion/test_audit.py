import json, sqlite3, unittest
from audit import audit, PREFIX


class Audit(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.executescript("CREATE TABLE events(seq integer primary key,t,kind,payload); CREATE TABLE meta(key,value); INSERT INTO meta VALUES('now',1440)")
        self.add({"type":"world_created","seed":1,"start":0,"pack_hash":2})
        for i in (1,2): self.add({"type":"born","id":i,"born":-16000000,"real":False,"profession":"builder","cash_minor":1000})

    def tearDown(self): self.db.close()
    def add(self,e,t=0):
        self.db.execute("INSERT INTO events(t,kind,payload) VALUES(?,?,?)",(t,e["type"],json.dumps(e)))
    def act(self,p,fx,ok=True):
        self.add({"type":"action_resolved","id":1,"intent":PREFIX+"test","actions":[{"primitive":p,"effects":fx,"minutes":60,"ok":ok,"price":{"minor":100}}]},600)
    def test_no_show_is_not_a_meeting(self):
        self.act({"kind":"meet","who":2},[[1,{"type":"relation","with":2,"d":-.03}]])
        r=audit(self.db); self.assertEqual(r["routes"],{"meet:missed":1}); self.assertEqual(r["groups"]["all"]["met"],0)
    def test_success_requires_effect_not_ok(self):
        self.act({"kind":"buy","category":"transit_pass_month"},[])
        with self.assertRaisesRegex(ValueError,"unsupported"):audit(self.db)
    def test_duplicate_pass_rejected(self):
        fx=[[1,{"type":"cash","amount":-100}],[1,{"type":"gain_item","category":"transit_pass_month","valid_days":30}]]
        self.act({"kind":"buy","category":"transit_pass_month"},fx);self.act({"kind":"buy","category":"transit_pass_month"},fx)
        with self.assertRaisesRegex(ValueError,"already owned"):audit(self.db)
    def test_wrong_debit_rejected(self):
        self.act({"kind":"buy","category":"transit_pass_month"},[[1,{"type":"cash","amount":-99}],[1,{"type":"gain_item","category":"transit_pass_month","valid_days":30}]])
        with self.assertRaisesRegex(ValueError,"debit"):audit(self.db)
    def test_two_debits_with_matching_sum_rejected(self):
        self.act({"kind":"buy","category":"transit_pass_month"},[[1,{"type":"cash","amount":-80}],[1,{"type":"cash","amount":-20}],
            [1,{"type":"gain_item","category":"transit_pass_month","valid_days":30}]])
        with self.assertRaisesRegex(ValueError,"one debit"):audit(self.db)
    def test_one_sided_meeting_rejected(self):
        self.act({"kind":"meet","who":2},[[2,{"type":"relation","with":1,"d":.1}]])
        with self.assertRaisesRegex(ValueError,"reciprocal"):audit(self.db)
    def test_unsuccessful_sale_cannot_take_money(self):
        self.act({"kind":"buy","category":"transit_pass_month"},[[1,{"type":"cash","amount":-100}]],False)
        with self.assertRaisesRegex(ValueError,"refusal changed"):audit(self.db)
    def test_refuse_private_world(self):
        self.add({"type":"born","id":3,"real":True})
        with self.assertRaisesRegex(ValueError,"fictional"):audit(self.db)
    def test_empty_population_is_not_evidence(self):
        self.db.execute("DELETE FROM events WHERE kind='born'")
        with self.assertRaisesRegex(ValueError,"empty"):audit(self.db)
    def test_two_participants_one_meeting(self):
        self.act({"kind":"meet","who":2},[[1,{"type":"relation","with":2,"d":.1}],[2,{"type":"relation","with":1,"d":.1}]])
        r=audit(self.db); self.assertEqual(r["routes"],{"meet:effect":1});self.assertEqual(r["groups"]["all"]["met"],2)


if __name__=="__main__": unittest.main()
