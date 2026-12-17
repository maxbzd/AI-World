import json,random,tempfile,unittest
from dataclasses import replace
from pathlib import Path
from fixtures import A,B,C,D,E,Q
from memory import retrieve,decide,enc,validate_events,MODES,SOURCES
from run import KEY,series,summary
from subprocess import run
QS={q.id:q for q in Q}
def see(id,events=E,mode='search',**kw):return retrieve(events,QS[id],mode,**kw)
def ans(id,**kw):return decide(see(id,**kw),QS[id])[0]
class Audit(unittest.TestCase):
    def test_frozen_universe(self):
        self.assertEqual(len(Q),26);self.assertEqual(set(KEY),set(QS));self.assertEqual(len({q.check for q in Q}),8)
    def test_empty(self):
        self.assertTrue(all(r['citation'] is None and r['answer'] is None for r in series('empty')))
    def test_no_other_resident(self):
        self.assertNotIn('S1',[c['key'] for c in see('secret')]);self.assertIsNone(ans('secret'))
    def test_unannounced_job_change(self):
        self.assertEqual(ans('j-before'),'weaver');self.assertNotIn('J2',[c['key'] for c in see('j-before')]);self.assertEqual(ans('j-after'),'keeper')
    def test_sources_and_day_not_removed(self):
        self.assertTrue(all({'source','day','key'}<=c.keys() for c in see('newprice9')))
    def test_no_world_transfer(self):
        self.assertNotIn('W1',[c['key'] for c in see('secret')]);self.assertEqual(ans('world'),'red')
    def test_same_name_binding(self):
        self.assertEqual((ans('iva'),ans('nina')),('settled','open'))
        self.assertEqual((ans('iva-city'),ans('nina-city')),(None,'West'))
    def test_old_kindness_not_alias(self):
        self.assertEqual((ans('met'),ans('stranger')),('yes',None))
    def test_admin_corrections_not_votes(self):
        noise=[replace(E[10],key=f'mis{i}',day=9,readers=((A,9),),source='rumour',subject='inn',field='price',value='14',text=QS['newprice30'].text) for i in range(20)]
        self.assertEqual(ans('newprice30',events=E+noise),'9')
    def test_expired_pledge(self):
        self.assertEqual(ans('pledge'),'active');self.assertEqual(ans('cancel'),'cancelled')
    def test_equal_minutes_cohorts(self):
        self.assertEqual({QS[i].day for i in ('graduate','enroll','practice')},{33})
        self.assertEqual([ans(i) for i in ('graduate','practice','enroll')],['22','22',None])
    def test_unseen_operand_not_saved_answer(self):
        q=replace(QS['graduate'],operand=17)
        self.assertEqual(decide(retrieve(E,q,'search'),q)[0],'34')
    def test_retains_correction_across_horizons(self):
        self.assertEqual([ans('correction'+str(d)) for d in (6,14,37)],['14','21','21'])
    def test_transfer_is_bounded(self):
        self.assertEqual(ans('transfer'),'258');self.assertIsNone(ans('unrelated'))
    def test_disagrees_with_confident_advice(self):
        self.assertEqual(ans('advice'),'closed');self.assertIsNone(ans('advice',drop='direct'))
    def test_explicit_unknown(self):
        for id in ('unverified','secret','unrelated','stranger','enroll','iva-city'):
            self.assertIsNone(ans(id))
    def test_recent_uses_delivery_not_occurrence(self):
        late=replace(E[0],key='late',day=0,readers=((A,30),))
        cards=see('nina',events=E+[late],mode='recent')
        c=next(c for c in cards if c['key']=='late')
        self.assertEqual((c['day'],c['received_day']),(0,30))
    def test_late_obsolete_letter_cannot_overwrite_newer_observation(self):
        late=replace(E[0],key='late-price',subject='inn',field='price',value='99',day=1,readers=((A,30),))
        self.assertEqual(ans('newprice30',events=E+[late]),'9')
    def test_reader_early_cutoff(self):
        e=replace(E[0],readers=((A,9),))
        self.assertEqual(retrieve([e],replace(QS['j-before'],day=8),'search'),[])
        self.assertEqual(retrieve([e],replace(QS['j-before'],day=9),'search')[0]['received_day'],9)
    def test_no_admission_metadata(self):
        for c in see('newprice8'):self.assertEqual(set(c),{'text','source','subject','field','value','key','day','received_day'})
    def test_same_budget(self):
        for m in MODES:
            for q in Q:
                for limit in (2,100,500,1800):
                    c=retrieve(E,q,m,budget=limit)
                    self.assertLessEqual(len(c),5);self.assertLessEqual(len(enc(c).encode()),limit)
    def test_invalid_arguments(self):
        for kw in ({'budget':False},{'budget':1},{'drop':'hidden'}):
            with self.assertRaises(ValueError):see('nina',**kw)
        with self.assertRaises(ValueError):see('nina',mode='unrestricted')
    def test_invalid_event(self):
        for b in [replace(E[0],day=True),replace(E[0],readers=((A,0),)),replace(E[0],readers=((A,1),(A,1))),replace(E[0],source='ghost')]:
            with self.assertRaises(ValueError):validate_events([b])
        with self.assertRaises(ValueError):validate_events([E[0],E[0]])
    def test_no_future(self):
        self.assertNotIn('P1',[c['key'] for c in see('oldprice')]);self.assertEqual(ans('oldprice'),'14')
    def test_permutation(self):
        shuffled=E.copy();random.Random(215).shuffle(shuffled)
        for m in MODES:
            for q in Q:self.assertEqual(retrieve(E,q,m),retrieve(shuffled,q,m))
    def test_time_permission_mutation_detected(self):
        rows=series('search',unsafe=True);self.assertGreater(sum(r['foreign_cards'] for r in rows),0)
        self.assertEqual(next(r['answer'] for r in rows if r['case_id']=='secret'),'blue')
    def test_retrieval_safe_despite_1000_distractors(self):
        fake=[replace(E[0],key=f'foreign{i}',readers=((B,1),),text=QS['secret'].text) for i in range(1000)]
        self.assertEqual(see('secret'),see('secret',events=E+fake))
    def test_all_ablations_same_denominator(self):
        for s in SOURCES:
            records=series('search',drop=s);self.assertEqual(len(records),len(Q));self.assertEqual(summary(records)['positive'],20)
            self.assertTrue(all(r['persona_or_time_violations']==0 for r in [summary(records)]))
    def test_metrics_are_not_all_accuracy(self):
        v=summary(series('empty'));self.assertEqual(v['correct'],6);self.assertEqual(v['answered_positive'],0)
        self.assertEqual(v['recall_at_5']['relevant'],20)
    def test_input_oracle_key_separation(self):
        import memory
        self.assertNotIn('KEY',vars(memory))
        self.assertTrue(all('reference' not in c for c in see('nina')))
if __name__=='__main__':unittest.main(verbosity=2)
