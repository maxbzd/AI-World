"""Black-box owner CLI read latency incl. process startup. Synthetic native data only."""
import argparse,json,math,sqlite3,statistics,subprocess,tempfile,time
from contextlib import closing
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('binary',type=Path);p.add_argument('--seed',type=int,default=117401)
a=p.parse_args();bin=a.binary.resolve();root=Path(__file__).resolve().parents[3];obs=[]
with tempfile.TemporaryDirectory(prefix='net117-bench-') as d:
    db=Path(d)/'scale.db'
    def cli(*xs,data=None):
        r=subprocess.run([bin,*map(str,xs)],cwd=root,input=json.dumps(data) if data else None,capture_output=True,text=True,check=True)
        return r.stdout
    cli('new','--db',db,'--seed',a.seed,'--residents',120)
    def mg(tp,*xs,data=None):return json.loads(cli('messenger','--db',db,tp,*xs,data=data))
    def timing(fn):
        fn();ms=[]
        for _ in range(25):
            start=time.perf_counter_ns();fn();ms.append((time.perf_counter_ns()-start)/1e6)
        return {'samples':len(ms),'median_ms':round(statistics.median(ms),3),'p95_ms':round(sorted(ms)[math.ceil(len(ms)*.95)-1],3)}
    stock=timing(lambda:mg('status'));r=mg('enable');rev=r['revision'];scope=r['world_id']
    def act(i,op):
        global rev
        r=mg('act',data={'world_id':scope,'actor':i,'service':'whatsapp','expected_revision':rev,'request_id':'measure'+str(rev),'op':op});rev=r['event_id'];return rev
    for i in (1,2,3):act(i,{'type':'enrol'})
    inv=act(1,{'type':'request_contact','to':2});act(2,{'type':'reply','invitation':inv,'accept':True})
    def view(i):return mg('view','--actor',i,'--world',scope,'--service','whatsapp')['view']
    n=0
    for count in (0,24,96):
        while n<count:
            act(1,{'type':'send','room':{'direct':2},'body':{'text':f'local sample {n}'},'ttl':None});n+=1
        assert len(view(2)['messages'])==n and view(3)['messages']==[]
        obs.append({'sent':n,'revision':rev,'actor':timing(lambda:view(2)),'bystander':timing(lambda:view(3)),'status':timing(lambda:mg('status'))})
    with closing(sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True)) as c:
        native_rows=c.execute('select count(*) from events').fetchone()[0]
    print(json.dumps({'unit':'local subprocess + native authorisation + JSON round trip','residents':120,'seed':a.seed,'off_status':stock,'rows_at_end':native_rows,'series':obs,'claim':'one workstation, no Windows or large-world extrapolation'}))

