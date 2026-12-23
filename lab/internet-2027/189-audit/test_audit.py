import json
import copy
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit
import unittest
from audit import check_turn, check_wallet, match_feed, cents, verify_feed, decode_event_json, event_date


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.entry=(2,1440,'effects',3,'{}')
        self.page={'head_seq':2,'last_seq':2,'events':[dict(seq=2,t=1440,date='2019-01-02 00:00',kind='effects',subject=3,payload={})]}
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


class FullFeedTests(unittest.TestCase):
    def setUp(self):
        self.payload={'targets':[7],'ops':[{'op':'add_cash','uah':12.34}],'note':'source'}
        self.row=(5,41,'god',7,json.dumps(self.payload))
        self.event={'seq':5,'t':41,'date':'2019-01-01 00:41','kind':'god','subject':7,'payload':copy.deepcopy(self.payload)}
        self.page={'head_seq':5,'last_seq':5,'events':[self.event]}

    def reject(self):
        with self.assertRaises(ValueError): match_feed([self.row],self.page)

    def test_qa_wrong_money(self):
        self.event['payload']['ops'][0]['uah']=-4000
        self.reject()

    def test_qa_wrong_recipient(self):
        self.event['payload']['targets']=[99]
        self.reject()

    def test_qa_payload_absent(self):
        del self.event['payload']
        self.reject()

    def test_missing_field(self):
        del self.event['payload']['note']
        self.reject()

    def test_added_field(self):
        self.event['payload']['verified']=True
        self.reject()

    def test_bool_recipient(self):
        self.row=(5,41,'god',7,'{"targets":[1]}')
        self.event['payload']={'targets':[True]}
        self.reject()

    def test_precision_not_binary_roundoff(self):
        self.row=(5,41,'god',7,'{"value":9007199254740993.0}')
        self.event['payload']=decode_event_json('{"value":9007199254740992.0}')
        self.reject()

    def test_number_format_equivalent(self):
        self.row=(5,41,'god',7,'{"amount":12.3400}')
        self.event['payload']={'amount':Decimal('12.34')}
        match_feed([self.row],self.page)

    def test_bad_json_duplicate_keys(self):
        with self.assertRaises(ValueError): decode_event_json('{"a":1,"a":2}')

    def test_bad_json_nonfinite(self):
        with self.assertRaises(ValueError): decode_event_json('{"amount":NaN}')

    def test_reseed_wrong_seed(self):
        self.row=(5,41,'reseeded',None,'{"seed":989}')
        self.event.update(kind='reseeded',subject=None,payload={'seed':990})
        self.reject()

    def test_typed_queue_wrong_subject(self):
        def payload(subject):
            return {'id':7,'effects':[[7,{'type':'life','record':{'change':'turn','choice':{'activity':'book','subject':subject}}}]]}
        self.row=(5,41,'effects',7,json.dumps(payload('planning')))
        self.event.update(kind='effects',payload=payload('credit'))
        self.reject()

    def test_typed_cancel_null_not_missing(self):
        self.row=(5,41,'effects',7,'{"effects":[[7,{"type":"life","record":{"change":"turn","choice":null}}]]}')
        self.event.update(kind='effects',payload={'effects':[[7,{'type':'life','record':{'change':'turn'}}]]})
        self.reject()

    def discovery(self):
        replay={'type':'discovery','event':{'truth':True}}
        cash={'type':'cash','amount':-2000}
        payload={'effects':[[2,replay]],'actions':[{'effects':[[1,cash],[1,replay]]}],'event':'visible root'}
        public=json.loads(json.dumps(payload))
        del public['effects'][0][1]['event'];del public['actions'][0]['effects'][1][1]['event']
        self.row=(5,41,'step',None,json.dumps(payload))
        self.event.update(kind='step',subject=None,payload=public)
        return payload

    def test_discovery_projection_allowed(self):
        self.discovery()
        self.assertEqual(match_feed([self.row],self.page),2)

    def test_discovery_hidden_replay_leak(self):
        raw=self.discovery()
        self.event['payload']=raw
        self.reject()

    def test_discovery_action_cash_mutated(self):
        self.discovery()
        self.event['payload']['actions'][0]['effects'][0][1]['amount']=0
        self.reject()

    def test_discovery_other_event_field_missing(self):
        self.discovery()
        del self.event['payload']['event']
        self.reject()

    def test_action_array_order(self):
        self.discovery()
        self.event['payload']['actions'][0]['effects'].reverse()
        self.reject()

    def test_null_payload_present(self):
        self.row=(5,41,'god',7,'null')
        self.event['payload']=None
        match_feed([self.row],self.page)
        del self.event['payload']
        self.reject()

    def verify(self,mutate=None):
        rows=[(i,41,'god',7,json.dumps({'amount':i})) for i in range(1,21)]
        def fetch(url):
            q=parse_qs(urlsplit(url).query);after=int(q['after'][0]);limit=int(q['limit'][0])
            subset=[r for r in rows if r[0]>after][:limit]
            p={'head_seq':20,'last_seq':subset[-1][0] if subset else after,
               'events':[dict(seq=r[0],t=r[1],date='2019-01-01 00:41',kind=r[2],subject=r[3],payload=json.loads(r[4])) for r in subset]}
            if mutate: mutate(p,after)
            return p
        return verify_feed(fetch,rows)

    def test_paged_feed_all_rows(self):
        self.assertEqual(self.verify(),{'events':20,'pages':4,'kinds':['god'],'replay_private_redactions':0})

    def test_corrupt_later_page(self):
        def mutate(p,after):
            if after==7:p['events'][0]['payload']['amount']=-1
        with self.assertRaises(ValueError):self.verify(mutate)

    def test_paged_feed_head_moved(self):
        def mutate(p,after):
            if after==7:p['head_seq']=21
        with self.assertRaises(ValueError):self.verify(mutate)

    def test_paged_feed_terminal_extra_row(self):
        def mutate(p,after):
            if after==20:p['events'].append(self.event)
        with self.assertRaises(ValueError):self.verify(mutate)


    def test_wrong_date(self):
        self.event['date']='2099-01-01 00:00'
        self.reject()

    def test_missing_date(self):
        del self.event['date']
        self.reject()

    def test_event_envelope_leak(self):
        self.event['event']={'truth':True}
        self.reject()

    def test_page_envelope_leak(self):
        self.page['replay_private']={'event':{'truth':True}}
        self.reject()

    def test_empty_terminal_envelope_leak(self):
        def mutate(p,after):
            if after==20:p['replay_private']={'event':{'truth':True}}
        with self.assertRaises(ValueError):self.verify(mutate)

    def test_missing_header_key(self):
        del self.page['last_seq']
        self.reject()

    def test_wrong_minute_with_matching_forged_date(self):
        self.event.update(t=42,date='2019-01-01 00:42')
        self.reject()

    def test_metadata_integral_type(self):
        for field in ('seq','t','subject'):
            old=self.event[field]
            self.event[field]=Decimal(old)
            self.reject()
            self.event[field]=old

    def test_later_cursor_wrong(self):
        def mutate(p,after):
            if after==7:p['last_seq']=15
        with self.assertRaises(ValueError):self.verify(mutate)

    def test_terminal_cursor_wrong(self):
        def mutate(p,after):
            if after==20:p['last_seq']=99
        with self.assertRaises(ValueError):self.verify(mutate)

    def test_non_discovery_event_retained_in_action(self):
        p={'actions':[{'effects':[[7,{'type':'cash','amount':12,'event':'observable'}]]}]}
        self.row=(5,41,'action_resolved',7,json.dumps(p))
        self.event.update(kind='action_resolved',payload=copy.deepcopy(p))
        match_feed([self.row],self.page)
        del self.event['payload']['actions'][0]['effects'][0][1]['event']
        self.reject()

    def test_calendar_epoch_and_negative(self):
        self.assertEqual(event_date(0),'2019-01-01 00:00')
        self.assertEqual(event_date(-1),'2018-12-31 23:59')
        self.assertEqual(event_date(1439),'2019-01-01 23:59')
        self.assertEqual(event_date(1440),'2019-01-02 00:00')

    def test_calendar_rollover_leap_day(self):
        self.assertEqual(event_date(365*1440),'2020-01-01 00:00')
        self.assertEqual(event_date((365+31+28)*1440+61),'2020-02-29 01:01')
        self.assertEqual(event_date((365+31+29)*1440),'2020-03-01 00:00')

    def test_calendar_out_of_bounds_fails_closed(self):
        with self.assertRaises(ValueError):event_date(2**63-1)
