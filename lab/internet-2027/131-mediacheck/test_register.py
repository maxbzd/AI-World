"""Small, deterministic synthetic unit controls; NOT labeled as native exercise."""
import copy, unittest, tempfile, sqlite3
from pathlib import Path
from verify import clock
from register import Reject, artists,cinema,shares
from gate import evaluate

def event(seq,t,k,data,eff,actor=1):
    action={'kind':k,**data}
    return seq,t,{},actor,action,{'seq':seq,'effect':eff}
def studio():
    cast=[dict(member=1,bps=7500,roles=['author']),dict(member=2,bps=2500,roles=['editor'])]
    def e(minutes=0,mix=None,pay=()):
        return dict(minutes_per_member=minutes,mix=mix,transfers=[dict(member=i,amount_minor=n) for i,n in pay])
    return [event(1,0,'found',{'title':'test'},e()),event(2,0,'invite',{'studio':1,'member':2},e()),
            event(3,0,'join',{'studio':1},e(),2),event(4,0,'plan',{'deal':dict(studio=1,slot=10,deadline=100,fee_minor=7,patron=5,cast=cast)},e()),
            event(5,1,'sign',{'project':4,'after_exit':True,'parts':[{'role':'author'}]},e()),
            event(6,1,'sign',{'project':4,'after_exit':True,'parts':[{'role':'editor'}]},e(),2),
            event(7,10,'record',{'project':4},e(45,{'lab':True})),
            event(8,55,'release',{'project':4},e(pay=[(5,-7),(1,5),(2,2)]),5)]
def film():
    link=dict(title_id=1,license_seq=1,service='youtube')
    def f(seq,t,k,data,actor,position=0,done=False,mins=0,amount=0):
        r=dict(seq=seq,link=link.copy(),author=1,work_id=11,position=position,completed=done,cost_minutes=mins,amount_minor=amount)
        return seq,t,{},actor,{'kind':k,**data},{'receipt':r}
    return [f(1,5,'release',dict(service='youtube',work_id=11,minutes=4,window=dict(premiere=5,until=100,price_minor=19)),1),
            f(2,8,'start',dict(link=link.copy(),minutes=4,quoted_minor=19),2,mins=4),
            f(3,12,'confirm',dict(start_seq=2),2,4,True,amount=19)]
class Checks(unittest.TestCase):
    def test_weighted_rounding(self):self.assertEqual(shares(7,studio()[3][4]['deal']['cast']),{1:5,2:2})
    def test_tie_by_member_not_order(self):self.assertEqual(shares(1,[dict(member=9,bps=5000),dict(member=2,bps=5000)]),{2:1,9:0})
    def test_duplicate_party(self):
        with self.assertRaises(Reject):shares(1,[dict(member=1,bps=5000)]*2)
    def test_free_shares(self):
        self.assertEqual(shares(0,[dict(member=1,bps=0),dict(member=2,bps=0)]),{})
        with self.assertRaises(Reject):shares(0,[dict(member=1,bps=5000),dict(member=2,bps=5000)])
    def test_valid_studio(self):self.assertEqual(artists(studio())['occupied_person_minutes'],90)
    def test_balanced_wrong_split(self):
        x=studio();p=x[-1][5]['effect']['transfers'];p[1]['amount_minor']+=1;p[2]['amount_minor']-=1
        with self.assertRaisesRegex(Reject,'wrong coauthor'):artists(x)
    def test_duplicate_release(self):
        x=studio();r=list(copy.deepcopy(x[-1]));r[0]=r[5]['seq']=9
        with self.assertRaisesRegex(Reject,'duplicate project'):artists(x+[r])
    def test_unsigned_performer(self):
        x=studio();del x[5]
        with self.assertRaisesRegex(Reject,'unsigned'):artists(x)
    def test_no_work_before_finish(self):
        x=studio();s=list(x[-1]);s[1]=54;x[-1]=s
        with self.assertRaisesRegex(Reject,'clock'):artists(x)
    def test_valid_film(self):self.assertEqual(cinema(film())['views'][-1]['payment_minor'],19)
    def test_two_unclosed_film_reservations(self):
        x=film();r=list(copy.deepcopy(x[1]));r[0]=r[5]['receipt']['seq']=3
        with self.assertRaisesRegex(Reject,'overlapping'):cinema(x[:2]+[r])
    def test_bound_to_actual_start(self):
        x=film();x[-1][4]['start_seq']=1
        with self.assertRaisesRegex(Reject,'detached'):cinema(x)
    def test_clip_not_full(self):
        x=film();x[-1][4]['kind']='clip'
        with self.assertRaisesRegex(Reject,'clip'):cinema(x)
    def test_one_minute_early(self):
        x=film();z=list(x[-1]);z[1]=11;x[-1]=z
        with self.assertRaisesRegex(Reject,'elapsed'):cinema(x)
    def test_license_expires_at_boundary(self):
        x=film();x[0][4]['window']['until']=12
        with self.assertRaisesRegex(Reject,'inactive'):cinema(x)
    def test_wrong_work_same_author(self):
        x=film();x[-1][5]['receipt']['work_id']=2
        with self.assertRaisesRegex(Reject,'wrong film'):cinema(x)
    def test_clock_unknown_is_not_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/'empty.db'
            with sqlite3.connect(db) as con:con.execute('create table events(seq,t,kind,subject,payload)')
            with self.assertRaisesRegex(Reject,'missing world'):clock(db)
            with sqlite3.connect(db) as con:con.execute("insert into events values(1,0,'world_created',null,'{}')")
            with self.assertRaisesRegex(Reject,'beyond'):clock(db,2)
            with self.assertRaisesRegex(Reject,'negative'):clock(db,-1)
            self.assertEqual(clock(db,1)['domestic_chores_minutes'],0)
    def test_gate_is_not_component_pass(self):
        x=evaluate();self.assertFalse(x['may_accepted']);self.assertEqual(x['conflicting_pairs'],21)
if __name__=='__main__':unittest.main()
