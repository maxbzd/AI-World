import json, unittest
from copy import deepcopy
from citycheck import Appointment, Mismatch, observe

class OracleContracts(unittest.TestCase):
    def setUp(self):
        self.k=Appointment(1,2,3,4,"kyiv","centre")
        self.where={1:("kyiv","centre"),2:("kyiv","centre"),3:("kyiv","centre"),4:("warsaw","wola")}
        self.pub=dict(id=1,phase="finished",host=1,artist=2,capacity=1,sold=1,attended=1,price_minor=1001,start=120,minutes=45,city="kyiv",district="centre")
        self.pub.update(title="Family night",service="Eventbrite",work=None,venue="Hall",revision=6,confirmed=True,own=None,invited_by=None)
        self.publics=[dict(self.pub,reserve_minor=0,income_minor=501),dict(self.pub,own={"seat":"attended","refund":0,"version":1}),dict(self.pub,own=None)]
        self.log=[];self.add(0,"effects",3,{"cause":"Операция афиши","effects":[[3,{"type":"cash","amount":-1001}]]})
        for a in (1,2,3):
            self.add(120,"action_resolved",a,{"intent":"Концерт","actions":[dict(ok=True,minutes=45,primitive=dict(kind="spend_time",activity="socialize",minutes=45),effects=[[a,{"type":"stat","stat":"skill" if a==2 else "mood","d":0.5}]])]})
        self.add(165,"effects",1,{"cause":"Расчёт концерта","effects":[[1,{"type":"cash","amount":501}],[2,{"type":"cash","amount":500}]]})
    def add(self,t,kind,owner,extra):
        self.log.append([len(self.log)+1,t,kind,owner,json.dumps(dict(type=kind,id=owner,**extra))])
    def check(self):return observe(self.log,self.k,*self.publics,self.where)
    def bad(self,reason):
        with self.assertRaisesRegex(Mismatch,reason):self.check()
    def test_valid(self):self.assertEqual(self.check()["net_minor"],0)
    def test_empty(self):self.log.clear();self.bad("sequence")
    def test_reordered(self):self.log.reverse();self.bad("sequence")
    def test_double_debit(self):self.log.append([6,*self.log[0][1:]]);self.bad("single debit")
    def test_typed_capacity(self):
        for p in self.publics:p["capacity"]=True
        self.bad("capacity|projection schema")
    def test_wrong_public_object(self):self.publics[1]["id"]=2;self.bad("view mismatch")
    def test_fake_receipt_identity(self):
        for p in self.publics:p["host"]=6
        self.bad("service identity")
    def test_empty_place(self):self.where.pop(4);self.bad("location")
    def test_wrong_place(self):self.where[3]=self.where[4];self.bad("location")
    def test_double_seat(self):
        for p in self.publics:p["sold"]=2
        self.bad("capacity|projection schema")
    def test_false_attendance(self):self.publics[1]["own"]["seat"]="registered";self.bad("ownership")
    def test_wrong_visit_time(self):self.log[3][1]=130;self.bad("visit time")
    def test_other_wallet(self):
        e=json.loads(self.log[0][4]);e["effects"][0][0]=2;self.log[0][4]=json.dumps(e);self.bad("single debit")
    def test_unwitnessed_effect(self):
        e=json.loads(self.log[3][4]);e["actions"][0]["effects"]=[];self.log[3][4]=json.dumps(e);self.bad("visit has no effect")
    def test_charged_again_at_entrance(self):
        e=json.loads(self.log[3][4]);e["actions"][0]["effects"].append([3,{"type":"cash","amount":-1}]);self.log[3][4]=json.dumps(e);self.bad("visit charged again")
    def test_wrong_cash_clock(self):self.log[-1][1]=120;self.bad("settlement time")
    def test_no_visit(self):del self.log[3];self.bad("visit ownership")
    def test_cross_actor_event(self):self.log[1][3]=6;self.bad("visit time or owner")
    def test_bad_primitive(self):
        e=json.loads(self.log[3][4]);e["actions"][0]["primitive"]["kind"]="unknown";self.log[3][4]=json.dumps(e);self.bad("visit duration")

    def test_qa_actor_moved_before_visit(self):
        self.add(119,"effects",3,{"cause":"переезд","effects":[[3,{"type":"move_city","city":"warsaw","district":"wola"}]]});self.bad("place|travel")
    def test_qa_actor_double_occupied(self):
        e=json.loads(self.log[3][4]);e["intent"]="Другое занятие";self.add(120,"action_resolved",3,{"intent":e["intent"],"actions":e["actions"]});self.bad("overlap")
    def test_qa_renamed_fee(self):
        self.add(0,"effects",3,{"cause":"Комиссия афиши","effects":[[3,{"type":"cash","amount":-1001}]]});self.bad("cash")
    def test_nested_role_leak(self):
        self.publics[1]["own"]["all_seats"]=[];self.bad("projection schema")
    def test_overlapping_negative_boundary(self):
        e=json.loads(self.log[3][4]);self.add(118,"action_resolved",3,{"intent":"Иная работа","actions":e["actions"]});self.bad("overlap")
    def test_touching_boundary(self):
        e=json.loads(self.log[3][4]);self.add(75,"action_resolved",3,{"intent":"Иная работа","actions":e["actions"]});self.assertEqual(self.check()["net_minor"],0)
    def test_move_mid_visit(self):
        self.add(130,"effects",3,{"cause":"переезд","effects":[[3,{"type":"move_to","district":"west"}]]});self.bad("place")
    def test_unsupported_money_algorithm(self):
        self.add(100,"payday",3,{"amount_minor":100});self.bad("unsupported event")
    def test_fabricated_host_payout(self):
        self.publics[0]["income_minor"]+=100;self.bad("organizer balance")
    def test_extra_charge_another_payer(self):
        self.add(0,"effects",4,{"cause":"Другой ярлык","effects":[[4,{"type":"cash","amount":-1}]]});self.bad("cash")
    def test_return_trip_without_transport(self):
        self.add(10,"effects",3,{"cause":"переезд","effects":[[3,{"type":"move_city","city":"warsaw","district":"wola"}]]});self.add(15,"effects",3,{"cause":"переезд","effects":[[3,{"type":"move_city","city":"kyiv","district":"centre"}]]});self.bad("travel")
    def test_qa_role_leak(self):
        self.publics[2]["all_seats"]=[{"actor":3,"seat":self.publics[1]["own"]}];self.bad("projection schema")
if __name__=="__main__":unittest.main()


