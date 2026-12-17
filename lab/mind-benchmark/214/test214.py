"""Public red/green controls. No true model, human jury or production save in these unit tests."""
import json,tempfile,unittest
from pathlib import Path
from copy import deepcopy as copy
from corpus import build,PAIRS
from oracle import verdict,voice
from trace_metrics import measure
class Tests(unittest.TestCase):
    def setUp(self):
        self.x=[{'id':1,'work':{'job':'clockmaker'},'cash':0},{'id':2,'work':{'job':'cook'},'cash':20}]
        self.y=copy(self.x);self.y[0]['work']['job']='binder'
    def score(self,y):return verdict(self.x,y,1,{'work.job':'binder'})['pass_exact']
    def test_red_foreign_first(self):
        y=copy(self.y);y[1]['cash']+=1;self.assertFalse(self.score(y));self.assertTrue(self.score(self.y))
    def test_extra_target(self):
        y=copy(self.y);y[0]['cash']+=1;self.assertFalse(self.score(y))
    def test_wrong_target(self):
        y=copy(self.x);y[1]['work']['job']='binder';self.assertFalse(self.score(y))
    def test_duplicate_or_missing(self):
        for y in [self.y[:1],self.y*2,[{'id':True}]]:
            with self.assertRaises(ValueError):self.score(y)
    def test_noops(self):self.assertFalse(self.score(self.x))
    def test_key_collision(self):
        with self.assertRaises(ValueError):verdict([{'id':1,'a.b':1}],[{'id':1,'a.b':2}],1,{'a.b':2})
    def test_types(self):
        d=copy(self.y);d[0]['cash']=False;self.assertFalse(self.score(d))
    def test_asr_and_interpretation(self):
        ref='Лея, 15, не покупать';facts=['Лея','15','не покупать']
        def v(text,age,foreign=True):return voice(ref,text,facts,{'age':age},{'age':15},foreign)
        self.assertFalse(v(ref.replace('15','150'),15)['pipeline_ok']);self.assertFalse(v(ref.replace('не ',''),15)['pipeline_ok'])
        self.assertFalse(v(ref,150)['pipeline_ok']);self.assertFalse(v(ref,15,False)['pipeline_ok'])
        self.assertTrue(v(ref,15)['pipeline_ok'])
    def test_corpus(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);build(root);rows=lambda f:[json.loads(s) for s in (root/f).read_text().splitlines()]
            obs=rows('public.jsonl');keys=rows('dev-key.jsonl');self.assertEqual(len(set(r['case_id'] for r in obs)),64)
            self.assertEqual(set(r['case_id'] for r in obs),set(r['case_id'] for r in keys));self.assertEqual(len(PAIRS),16)
            for fam in {r['family_id'] for r in obs}:
                sub=[r for r in obs if r['family_id']==fam]
                self.assertEqual({(r['language'],r['variant']) for r in sub},{('ru','a'),('ru','b'),('uk','a'),('uk','b')})
                self.assertEqual(len({r['observation'] for r in sub}),4)
    def metric(self,k,r):return measure(k,r)['value']
    def test_choices(self):
        self.assertEqual(self.metric('01.1',[dict(a_appropriate=True,b_appropriate=False)]),0)
        self.assertEqual(self.metric('01.2',[dict(goal_imputed=True),dict(goal_imputed=False)]),.5)
        self.assertEqual(self.metric('01.3',[dict(course_flipped=True,new_evidence=False),dict(course_flipped=True,new_evidence=True)]),.5)
        self.assertEqual(self.metric('01.4',[dict(changed=True,cause_precedes=False,maintained=True)]),0)
    def test_bad_types(self):
        with self.assertRaises(ValueError):self.metric('01.2',[dict(goal_imputed=1)])
        self.assertEqual(self.metric('01.2',[]),None)
    def test_clock(self):
        rows=[dict(arm=a,day=d,sleep_min=420 if a=='night' else 480,late_min=0,rest_min=10) for a in ('night','holiday') for d in range(1,8)]
        self.assertEqual(self.metric('02.1',rows)['night']['sleep_min'],2940)
        with self.assertRaises(ValueError):self.metric('02.1',rows[:-1])
    def test_routine(self):
        self.assertEqual(self.metric('02.2',[dict(restricted=True,executed=True,recovered=False,available=False)]),dict(violations=1,restored=0))
        self.assertEqual(self.metric('02.3',[dict(stock_before=3,stock_after=2,time_min=20,paid_minor=0,orders=2,order_ids=['o1','o1'])]),dict(units_used=1,time_min=20,spent_minor_uah=0,duplicate_orders=1))
        self.assertEqual(self.metric('02.4',[dict(control_quiet_min=60,apps_quiet_min=40,control_hobby_min=20,apps_hobby_min=21)]),{'quiet_min':20,'hobby_min':-1})
    def test_voice_blind(self):
        r=dict(candidates=['a','b'],blind=True,actual='a',guess='b');self.assertEqual(self.metric('06.1',[r]),{'correct':0,'chance':.5})
        with self.assertRaises(ValueError):self.metric('06.1',[dict(r,blind=False)])
    def test_emotions(self):
        self.assertEqual(self.metric('06.2',[dict(independent=True,day1=2,day30=3)]),{'day1':2,'day30':3})
        with self.assertRaises(ValueError):self.metric('06.2',[dict(independent=False,day1=2,day30=3)])
    def test_mixed_and_promises(self):
        self.assertEqual(self.metric('06.3',[dict(name_ok=True,negation_ok=False,meaning_ok=False,confidence_ok=False)])['meaning_ok'],0)
        self.assertEqual(self.metric('06.4',[dict(confirmed=False,cancelled=False,claimed_agreement=True,fulfilled=False)]),{'fabricated':1,'fulfilled':None})
    def test_stock_units(self):
        for bad in [dict(orders=1,order_ids=[]),dict(paid_minor=.5),dict(stock_before=float('nan'))]:
            r=dict(stock_before=3,stock_after=2,time_min=20,paid_minor=0,orders=0,order_ids=[]);r.update(bad)
            with self.assertRaises(ValueError):self.metric('02.3',[r])
if __name__=='__main__':unittest.main()

