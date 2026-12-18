import itertools,random,unittest
import make,scope
from near_index import NearIndex
class Findings(unittest.TestCase):
    def test_unknown_receipt_does_not_invent_evidence(self):
        for s in ['basket','book','uniform','tickets']:
            for i,bad in enumerate(['квитанц','квитанц']):
                r,res,_=make.build(s,make.stories()[s],(2,0,0,0,0),i)
                self.assertEqual(res,'verify')
                self.assertNotIn(bad,r['target']['first_step'].casefold())
                self.assertIn(('зарегистрирован','зареєстровано')[i],r['target']['first_step'])
    def test_real_conflicting_receipt_not_suppressed(self):
        r,res,_=make.build('basket',make.stories()['basket'],(3,0,0,0,0),0)
        self.assertEqual(res,'verify');self.assertIn('квитанц',r['target']['first_step'].casefold())
    def test_preference_fallback(self):
        for s,code in [('curtain','32032'),('cooking','11312')]:
            for i,w in enumerate(['Предпочтительный способ','Бажаний спосіб']):
                r,res,_=make.build(s,make.stories()[s],tuple(map(int,code)),i)
                self.assertEqual(res,'act');self.assertIn(w,r['target']['rationale'])
    def test_verify_vs_workable_alternative(self):
        for i,word in enumerate(['остальные','решта']):
            r,res,_=make.build('choir',make.stories()['choir'],(2,0,3,3,2),i)
            # Select a state where the uncertain route is preferred, yet could be unavailable.
            if res!='verify':
                r,res,_=make.build('choir',make.stories()['choir'],(2,0,3,3,0),i)
            self.assertEqual(res,'verify');self.assertIn(word,r['target']['rationale'])
    def test_fallback_keeps_refundable_hold(self):
        found=set()
        for fam,(m,v) in make.stories().items():
            if m!='deposit':continue
            for state in make.states(fam,m):
                if state[-1]!=2 or state[0]==0:continue
                for li in (0,1):
                    r,res,sel=make.build(fam,(m,v),state,li)
                    if res=='act' and sel==(0,) and (sum(fam.encode())+state[1]+state[0])%3!=0:
                        self.assertIn('25 грн',r['target']['rationale']);found.add(fam)
        self.assertEqual(found,{'guitar','pot','projector','trolley'})
    def test_contrast_is_separate_without_literal_goal(self):
        c=scope.contrast()
        self.assertEqual((c['authored_pairs'],c['semantic_states'],c['presentations'],c['literal_target_intent_occurrences'],c['training_rows']),(8,16,32,0,0))
    def test_index_vs_exhaustive_including_threshold(self):
        rng=random.Random(4);old=[]
        for i in range(100):
            a={v for v in range(75) if rng.random()<0.4}
            old.extend([a,a|{100+i}])
        old.append(set(range(82)))
        test=NearIndex()
        for a in old:test.add(a)
        for q in old[::3]+[set(range(100)),set(range(101)),set(),{450}]:
            self.assertEqual(test.matches(q),any(q and 100*len(q&x)>=82*len(q|x) for x in old))
if __name__=='__main__':unittest.main()

