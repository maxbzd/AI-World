import unittest
from collections import Counter
import audit as a

REQ = dict(metric="cash", since=0, behind=True, reserve=5300)
PLAN = "По неделям (₴): 2120; 1060; 1060; 1060"
FLAT = "По неделям (₴): 1325; 1325; 1325; 1325"


def step(seq, actor, primitive, effects=(), minute=None, ok=True, cost=10):
    return a.Step(a.Point(seq,0,minute or seq),actor,
                  dict(primitive=primitive,effects=effects,ok=ok,minutes=cost))


def order(op, **kw):
    return dict(kind="society",op=op,deal=1,**kw)


def mail(actor, text):
    return [(actor,dict(type="message",to=3-actor,text=text))]


def cash():
    return [(1,dict(type="cash",amount=-25000)),(2,dict(type="cash",amount=25000))]


def sequence(plan=PLAN):
    return [
        step(1,1,order("strategy",metric="cash")),
        step(2,1,order("routine",to=2,request={**REQ,"since":1}),
             mail(1,"Есть заказ №1 за 250 ₴, срок 10 дн. План")),
        step(3,2,order("accept"),mail(2,"По договору №1")),
        step(4,2,order("deliver",text=plan),mail(2,"Готово №1 "+plan),cost=70),
        step(5,1,order("pay"),cash()),
    ]


def ledger(steps):
    return a.audit(steps,Counter())


class AuditTests(unittest.TestCase):
    def test_labels_ignore_order_not_coverage(self):
        q = a.QUESTIONS["fitness"]
        self.assertEqual(a.label(" ".join([q[3],q[0],q[1]])),("fitness",True,0))
        for bad in ["???"," ".join([q[0],q[0],q[1]]),PLAN+" 1",PLAN+"; 0"]:
            with self.assertRaises(ValueError):
                a.label(bad)

    def test_operation_not_just_nominal(self):
        self.assertEqual(a.label(PLAN),a.signature(REQ))
        self.assertNotEqual(a.label(FLAT),a.signature(REQ))
        with self.assertRaisesRegex(ValueError,"wrong result"):
            ledger(sequence(FLAT))

    def test_unlinked_goal(self):
        events=sequence()
        events[1].p["request"]["since"]=2
        with self.assertRaisesRegex(ValueError,"goal link"):
            ledger(events)

    def test_duplicate_transfer_and_second_action(self):
        events=sequence()
        with self.assertRaisesRegex(ValueError,"closed"):
            ledger(events+[events[-1]])
        events[-1].action["effects"]+=cash()
        with self.assertRaisesRegex(ValueError,"money"):
            ledger(events)

    def test_money_on_failure(self):
        events=sequence()
        events[-1].action["ok"]=False
        with self.assertRaisesRegex(ValueError,"rejected transfer"):
            ledger(events)

    def test_end_after_death(self):
        events=sequence()
        death=a.Death(a.Point(5,0,5),2)
        count,_=ledger(events[:-1]+[death])
        self.assertEqual(count["end_bereaved"],1)
        with self.assertRaisesRegex(ValueError,"closed"):
            ledger(events[:-1]+[death,events[-1]])

    def test_late_and_refusal(self):
        events=sequence()
        at=events[-2].point.minute+7*a.DAY
        events[-1]=step(5,1,order("cancel"),mail(1,"Отмена №1"),at)
        c,_=ledger(events)
        self.assertEqual(c["late_delivered"],1)
        self.assertEqual(c["buyer_cancel"],1)
        events[-1]=step(5,1,order("pay"),cash(),at)
        with self.assertRaisesRegex(ValueError,"deadline"):
            ledger(events)

    def test_deposit_is_a_candidate_only_in_the_right_week(self):
        events=sequence()
        def deposits(offsets):
            return [step(6+i,1,dict(kind="deposit"),
                         [(1,dict(type="deposit_move", amount_minor=n*100))],
                         5+week*7*a.DAY) for i,(week,n)
                    in enumerate(zip(offsets,[2120,1060,1060,1060]))]
        self.assertEqual(ledger(events+deposits([1,2,3,4]))[0]["full_schedule"],1)
        self.assertEqual(ledger(events+deposits([1,1,1,1]))[0]["full_schedule"],0)

    def test_before_checks_clock_and_journal(self):
        self.assertFalse(a.Point(1,0,40).before(a.Point(2,0,30)))
        self.assertFalse(a.Point(2,0,40).before(a.Point(1,0,50)))
