"""A real-world-save regression, not a projection unit test. Run in checkout root.
python disclosure.py SERVER extended-worlds/175303-on.sqlite
For the optional actual WS experiment pass also AIWORLD_CLI; all writes go to temp worlds.
"""
import asyncio,contextlib,json,os,pathlib,re,sqlite3,subprocess,sys,tempfile,urllib.request
MARK='Местная традиция · практическое занятие'
def hasmark(x):return MARK in json.dumps(x,ensure_ascii=False)
@contextlib.contextmanager
def serve(binary,db):
    env=dict(os.environ,AIWORLD_CULTURE='1',AIWORLD_MIND='mock',AIWORLD_PARALLEL='0',AIWORLD_SOCIAL='')
    c=subprocess.Popen([binary,'--db',str(db),'--port','0'],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    try:
        line=c.stdout.readline();port=int(re.search(r'127\.0\.0\.1:(\d+)',line).group(1));yield port
    finally:
        c.terminate()
        try:c.wait(5)
        except subprocess.TimeoutExpired:c.kill();c.wait()
def get(port,path):
    op=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with op.open(f'http://127.0.0.1:{port}'+path,timeout=60) as r:return json.load(r)
def probe(binary,original):
    expected='Попрактиковаться · Управление командой';failed=[]
    with tempfile.TemporaryDirectory() as tmp:
        f=pathlib.Path(tmp)/'probe.db'
        with sqlite3.connect(pathlib.Path(original).resolve().as_uri()+'?mode=ro',uri=True) as src,sqlite3.connect(f) as dst:src.backup(dst)
        with sqlite3.connect(f) as db:
            raw={n:(t,k,i,json.loads(p)) for n,t,k,i,p in db.execute('select seq,t,kind,subject,payload from events order by seq')}
        assert raw[1654][3]['intent']==MARK and raw[1654][3]['actions'][0]['culture']['step']=='adopt'
        assert hasmark(raw[1698][3]['recalled'])
        with serve(binary,f) as port:
            after=0;count=0;pages=0;marks=0
            while after<len(raw):
                page=get(port,f'/api/events?after={after}&limit=89');pages+=1
                for row in page['events']:
                    n=row['seq'];a=row['payload'];t,k,i,private=raw[n]
                    assert n==after+1 and (row['t'],row['kind'],row['subject'])==(t,k,i)
                    after=n;count+=1
                    if hasmark(a):failed.append(f'event:{n}')
                    if n==1654 and a.get('intent')!=expected:failed.append('adopt-label')
                    for left,right in zip(private.get('actions',[]),a.get('actions',[]),strict=True):
                        assert 'culture' not in right
                        if 'culture' in left:
                            marks+=1;assert {k:v for k,v in left.items() if k!='culture'}==right
                assert page['last_seq']==after and page['head_seq']==len(raw)
            one=get(port,'/api/events?after=1653&limit=1')['events'];assert len(one)==1 and one[0]['seq']==1654
            if one[0]['payload'].get('intent')!=expected:failed.append('single-page')
            for route in ['/api/world','/api/resident/3','/api/news','/api/stats','/api/rankings']:
                if hasmark(get(port,route)):failed.append(route)
        with sqlite3.connect(f) as db:
            after_raw={n:(t,k,i,json.loads(p)) for n,t,k,i,p in db.execute('select seq,t,kind,subject,payload from events order by seq')}
        assert after_raw==raw
        result=dict(rows=count,pages=pages,owner_marks=marks,public_exact_actions=marks,owner_journal_unchanged=True,failures=failed)
        print(json.dumps(result,ensure_ascii=False),flush=True)
        assert not failed,f'public decision classifier observable: {failed}'
async def ws_probe(binary,cli):
    import websockets
    with tempfile.TemporaryDirectory() as tmp:
        db=pathlib.Path(tmp)/'before.db';e=dict(os.environ,AIWORLD_CULTURE='1',AIWORLD_MIND='mock',AIWORLD_PARALLEL='0',AIWORLD_SOCIAL='')
        subprocess.run([cli,'new','--seed','175303','--residents','24','--db',db],env=e,check=True,stdout=subprocess.DEVNULL)
        subprocess.run([cli,'run','--db',db,'--days','56','--mind','mock','--parallel','0'],env=e,check=True,stdout=subprocess.DEVNULL)
        with serve(binary,db) as port:
            async with websockets.connect(f'ws://127.0.0.1:{port}/ws',max_size=32*1024*1024,proxy=None) as ws:
                hello=json.loads(await ws.recv());after=hello['last_seq'];first=after;found=False;state=False
                await ws.send(json.dumps({'type':'run','days':28}))
                while True:
                    msg=json.loads(await asyncio.wait_for(ws.recv(),90))
                    assert not hasmark(msg),msg['type']
                    if msg['type']=='events':
                        for row in msg['events']:
                            assert row['seq']==after+1;after=row['seq']
                            if row['seq']==1654:
                                a=row['payload']['actions'][0]
                                assert row['payload']['intent']=='Попрактиковаться · Управление командой' and a['minutes']==90 and 'culture' not in a
                                found=True
                    elif msg['type']=='state':state=True
                    elif msg['type']=='run_finished':break
                    elif msg['type']=='error':raise RuntimeError(msg)
                assert found and state
                print(json.dumps(dict(ws_first=first+1,ws_last=after,ws_real_adopt=found,ws_world_state=state)),flush=True)
if __name__=='__main__':
    b=str(pathlib.Path(sys.argv[1]).resolve());probe(b,sys.argv[2])
    if len(sys.argv)>3:asyncio.run(ws_probe(b,str(pathlib.Path(sys.argv[3]).resolve())))
