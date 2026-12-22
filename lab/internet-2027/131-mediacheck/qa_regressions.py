"""Independent-review counterexamples. Small synthetic controls; no simulator/build needed."""
import copy,json,sqlite3,tempfile,unittest
from pathlib import Path
from test_register import film,event
from register import audit,artists,music,cinema,Reject

def grant(after_exit,rejoin=False,depart=True):
    e=lambda m=0,mix=None,pay=():dict(minutes_per_member=m,mix=mix,transfers=[dict(member=i,amount_minor=v) for i,v in pay])
    cast=[dict(member=17,bps=6000,roles=['author']),dict(member=29,bps=4000,roles=['editor'])]
    evs=[event(12,0,'found',{'title':'Synthetic'},e(),17),event(13,1,'invite',{'studio':12,'member':29},e(),17),
       event(14,2,'join',{'studio':12},e(),29),event(15,3,'plan',{'deal':dict(studio=12,slot=20,deadline=95,fee_minor=10,patron=33,cast=cast)},e(),17),
       event(16,4,'sign',{'project':15,'after_exit':False,'parts':[{'role':'author'}]},e(),17),
       event(17,4,'sign',{'project':15,'after_exit':after_exit,'parts':[{'role':'editor'}]},e(),29),
       event(18,20,'record',{'project':15},e(45,{'lab':True}),17)]
    if depart:evs.append(event(19,66,'leave',{'studio':12},e(),29))
    if rejoin:evs+= [event(20,67,'invite',{'studio':12,'member':29},e(),17),event(21,68,'join',{'studio':12},e(),29)]
    return evs+[event(22,69,'release',{'project':15},e(pay=[(33,-10),(17,6),(29,4)]),33)]

def playlist(public,listener):
    def r(seq,t,actor,kind,e,**kw):return seq,t,{},actor,dict(kind=kind,**kw),dict(effect=e)
    evs=[r(11,10,10,'release',{'effect':'published'},song=9,service='spotify'),
         r(12,10,22,'playlist',{'effect':'collected'},releases=[11],public=public),
         r(13,10,listener,'start',{'effect':'reserved','until_minute':13},release=11,limit_minutes=3,playlist=12)]
    return music(evs,{(10,9):('song',3)},{(10,9):6})

def native_film(kind,*,owner=1,publish=True):
    with tempfile.TemporaryDirectory() as d:
        f=Path(d)/'test.db'
        with sqlite3.connect(f) as c:
            c.execute('create table events(seq,t,kind,subject,payload)')
            def add(seq,t,k,**fields):
                c.execute('insert into events values(?,?,?,null,?)',(seq,t,k,json.dumps(dict(type=k,**fields))))
            add(1,0,'world_created',seed=503)
            add(2,0,'action_resolved',actions=[{'ok':True,'effects':[[owner,{'type':'start_work','work':{'id':11,'kind':kind}}]]}])
            add(3,1,'work_monthly',id=owner,work=11,finished_quality=5 if publish else None)
            for seq,t,_,actor,a,r in film():
                # Offset source references past the minimal native Work history.
                if a.get('link'):a['link'].update(title_id=4,license_seq=4)
                if 'start_seq' in a:a['start_seq']+=3
                v=r['receipt'];v['link'].update(title_id=4,license_seq=4);v['seq']+=3
                req=dict(actor=actor,action=a,request_id=str(seq),world_id='world503',expected_revision=seq+2,expected_minute=t)
                add(seq+3,t,'cinema_v1',record=dict(payload_version=1,receipt=v,request=req))
        return audit(f,'cinema_v1')

class Review(unittest.TestCase):
    def test_grant_expires_when_membership_ends(self):
        with self.assertRaisesRegex(Reject,'grant'):artists(grant(False))
    def test_rehiring_is_not_the_same_admission(self):
        with self.assertRaisesRegex(Reject,'grant'):artists(grant(False,rejoin=True))
    def test_signed_after_exit_and_continuous_membership(self):
        for e in [grant(True),grant(False,depart=False)]:self.assertEqual(len(artists(e)['releases']),1)
    def test_private_playlist_nonowner(self):
        with self.assertRaisesRegex(Reject,'private playlist'):playlist(False,35)
    def test_private_owner_and_public_listener(self):
        playlist(False,22);playlist(True,35)
    def test_film_cannot_be_a_song(self):
        with self.assertRaisesRegex(Reject,'published film'):native_film('song')
    def test_wrong_author_or_unfinished_film(self):
        for kw in ({'owner':7},{'publish':False}):
            with self.assertRaisesRegex(Reject,'published film'):native_film('film',**kw)
    def test_actual_native_film(self):
        self.assertEqual(native_film('film')['register']['views'][0]['payment_minor'],19)
    def test_negative_over_cap_or_noninteger_ticket(self):
        for value in (-3,1000001,True,1.5):
            with self.subTest(value=value):
                x=film();x[0][4]['window']['price_minor']=x[1][4]['quoted_minor']=x[2][5]['receipt']['amount_minor']=value
                with self.assertRaisesRegex(Reject,'price|amount|quote'):cinema(x)
    def test_zero_and_cap_ticket(self):
        for val in (0,1000000):
            x=film();x[0][4]['window']['price_minor']=x[1][4]['quoted_minor']=x[2][5]['receipt']['amount_minor']=val
            self.assertEqual(cinema(x)['views'][-1]['payment_minor'],val)
if __name__=='__main__':unittest.main()
