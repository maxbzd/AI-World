import json
import unittest
from audit import check_turn, check_wallet, match_feed, cents


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.entry=(2,1440,'effects',3,'{}')
        self.page={'head_seq':2,'last_seq':2,'events':[dict(seq=2,t=1440,kind='effects',subject=3)]}
        self.choice={'activity':'book','subject':'planning','text':'','who':0}

    def turn(self,actor=3,record=None,multiple=False):
        effect={'type':'life','record':{'change':'turn','choice':self.choice if record is None else record}}
        return (*self.entry[:4],json.dumps({'id':3,'effects':[[actor,effect]]*(2 if multiple else 1)}))

    def test_valid_feed(self): match_feed([self.entry],self.page)
    def test_empty_feed(self):
        with self.assertRaises(ValueError): match_feed([],dict(events=[],head_seq=0,last_seq=0))
    def test_wrong_feed_subject(self):
        self.page['events'][0]['subject']=6
        with self.assertRaises(ValueError): match_feed([self.entry],self.page)
    def test_wrong_head(self):
        self.page['head_seq']=9
        with self.assertRaises(ValueError): match_feed([self.entry],self.page)
    def test_repeated_event(self):
        self.page['events']*=2
        with self.assertRaises(ValueError): match_feed([self.entry],self.page)
    def test_valid_wallet(self): check_wallet({3:10,4:2},{3:1244,4:2},3,1234)
    def test_extra_debit(self):
        with self.assertRaises(ValueError): check_wallet({3:10,4:2},{3:1244,4:0},3,1234)
    def test_missing_resident(self):
        with self.assertRaises(ValueError): check_wallet({3:0,4:0},{3:1234},3,1234)
    def test_precision(self):
        self.assertEqual(cents(12.34),1234)
        with self.assertRaises(ValueError): cents(12.345)
    def test_turn(self): check_turn(self.turn(),3,self.choice)
    def test_wrong_turn_target(self):
        with self.assertRaises(ValueError): check_turn(self.turn(actor=7),3,self.choice)
    def test_wrong_subject(self):
        with self.assertRaises(ValueError): check_turn(self.turn(record={**self.choice,'subject':'credit'}),3,self.choice)
    def test_extra_turn_effect(self):
        with self.assertRaises(ValueError): check_turn(self.turn(multiple=True),3,self.choice)
