"""Exercise actual weekly reflections on two copies, unlike manually authored interventions."""
import argparse, json, sqlite3, subprocess, tempfile
from contextlib import closing
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('binary',type=Path);p.add_argument('--seed',type=int,default=117193);a=p.parse_args()
binary=str(a.binary.resolve());root=Path(__file__).resolve().parents[3]
def cli(*xs,data=None):
    r=subprocess.run([binary,*map(str,xs)],text=True,input=json.dumps(data) if data else None,capture_output=True,cwd=root,check=True);return r.stdout
def read(db):
    with closing(sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True)) as c:
        return [(row[0],row[1],json.loads(row[2])['record']['request']) for row in c.execute("select seq,t,payload from events where kind='messenger117' order by seq")]
with tempfile.TemporaryDirectory(prefix='117-native-') as d:
    initial=Path(d)/'input.db';cli('new','--db',initial,'--seed',a.seed,'--residents',40)
    st=json.loads(cli('messenger','--db',initial,'enable'));scope=st['world_id'];rev=st['revision']
    def act(actor,tp,**props):
        global rev
        req=dict(world_id=scope,expected_revision=rev,request_id='owner'+str(rev),actor=actor,service='viber',op=dict(type=tp,**props))
        rev=json.loads(cli('messenger','--db',initial,'act',data=req))['event_id'];return rev
    for i in range(1,22):act(i,'enrol')
    group=act(1,'create_group',name='Synthetic neighbourhood')
    invited={i:act(1,'invite',group=group,to=i) for i in range(2,22)}
    act(1,'cancel',invitation=invited[21])
    act(20,'reply',invitation=invited[20],accept=False)
    def stage(name):
        db=Path(d)/(name+'.db')
        with closing(sqlite3.connect('file:'+str(initial)+'?mode=ro',uri=True)) as src,closing(sqlite3.connect(db)) as dst:src.backup(dst)
        return db
    out=[]
    for mode in ['A','A2','OFF']:
        db=stage(mode)
        if mode=='OFF':cli('messenger','--db',db,'disable')
        cli('run','--db',db,'--days',14);records=read(db)
        auto=[(t,r['actor'],r['op']['accept']) for _,t,r in records if r['request_id'].startswith('sim.')]
        assert all(t>0 and a not in (20,21) for t,a,ok in auto);assert len(auto)==len({i for _,i,_ in auto})
        out.append(auto)
    assert out[0]==out[1] and out[2]==[] and any(ok for t,i,ok in out[0]) and any(not ok for t,i,ok in out[0]),out
    print(json.dumps({'seed':a.seed,'residents':40,'initially_invited':20,'manual_decline':20,'revoked_before_decision':21,'days':14,'auto_reply':len(out[0]),'auto_accept':sum(ok for t,i,ok in out[0]),'auto_decline':sum(not ok for t,i,ok in out[0]),'earliest_minute':min(t for t,i,ok in out[0]),'last_minute':max(t for t,i,ok in out[0]),'identical_repeat':True,'off':len(out[2]),'evidence':out[0]}))

