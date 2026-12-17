"""Drive only temporary local R6 profiles. No network outside the spawned app."""
import contextlib, hashlib, json, os, pathlib, socket, sqlite3, subprocess, tempfile, time, urllib.request, urllib.error
from pathlib import Path

def digest(db,where="1"):
    with sqlite3.connect(db) as c:
        rows=c.execute(f"select t,kind,subject,payload from events where {where} order by seq").fetchall()
    return len(rows),hashlib.sha256(json.dumps(rows,ensure_ascii=False).encode()).hexdigest()

@contextlib.contextmanager
def desktop(binary, folder, enabled, home=None):
    with socket.socket() as sk:
        sk.bind(("127.0.0.1",0)); port=sk.getsockname()[1]
    url=f"http://127.0.0.1:{port}"
    proc=subprocess.Popen([str(Path(binary).resolve()),"--port",str(port),"--data",str(folder),"--no-browser"],
        env=dict(os.environ,AIWORLD_HOME=str(home or Path.cwd()),AIWORLD_MAPS=str(int(enabled)),AIWORLD_NO_BROWSER="1"),
        stdout=subprocess.DEVNULL)
    def call(path,body=None,error=False):
        req=urllib.request.Request(url+path,data=json.dumps(body).encode() if body is not None else None,
            headers={"content-type":"application/json","X-AIWorld":"1"})
        try:
            with urllib.request.urlopen(req,timeout=30) as f:v=json.load(f)
        except urllib.error.HTTPError as e:
            data=e.read().decode()
            if error: return dict(status=e.code,error=data)
            raise RuntimeError((path,e.code,data))
        assert not error,(path,v)
        return v
    try:
        for _ in range(200):
            if proc.poll() is not None: raise RuntimeError("Desktop exited")
            try:
                if call('/app/api/ping')['pid']==proc.pid:break
            except (OSError,ValueError):
                time.sleep(.05)
        else: raise RuntimeError('Desktop unavailable')
        yield call,url,proc.pid
    finally:
        proc.terminate()
        proc.wait(timeout=15)

def create(call,folder,seed):
    info=call('/app/api/worlds',dict(name='Карта '+str(seed),residents=80,seed=seed))
    assert info['opened'],info
    return info['id'],folder/'worlds'/info['id']/'world.db'

def instrument(call,world,db):
    # Test data only, never a production fallback. Use actual FoundBusiness effects
    # in an explicitly closed, isolated R6 database.
    state=call('/api/world')
    assert world==state['world_id']
    residents=[r for r in state['residents'] if r['alive'] and r['age']>=18]
    local=[r['id'] for r in residents if r['city']=='kyiv']
    assert len(local)>=2
    owner=local[0]
    ids=[owner,local[1]]
    start=max([b['id'] for b in state['businesses']]+[0])+1
    call('/app/api/world/close',{})
    assert db.is_file()
    with sqlite3.connect(db) as c:
        for n,(city,district,label) in enumerate([
            ('kyiv','pecherskyi','Лист и кофе'),('kyiv','podilskyi','Лист и кофе'),
            ('warsaw','wola','Kawa i list'),('warsaw','other','Тихий двор')]):
            d=dict(type='found_business',id=start+n,name=label,archetype='food_venue',pitch='Вымышленное место',
                fit=.6,capital_minor=100000,city=city,district=district,target_staff=2,wage_minor=1300000)
            event=dict(type='effects',id=owner,cause='map156_control',effects=[[owner,d]])
            c.execute("insert into events(t,kind,subject,payload) values(?,?,?,?)",(state['now_minutes'],'effects',owner,json.dumps(event)))
    call(f'/app/api/worlds/{world}/open',{})
    return start,ids

if __name__=='__main__':
    import sys
    with tempfile.TemporaryDirectory() as d:
        folder=Path(d)
        with desktop(sys.argv[1],folder,False) as (call,url,pid):
            for seed in [156001,156002]:
                world,db=create(call,folder,seed)
                s=call('/api/world')
                print('stock',seed,len(s['businesses']),digest(db),s.get('maps_available'))
                print('negative',call('/app/api/maps',dict(op='check',world_id=world),error=True))
                start,ids=instrument(call,world,db)
                s=call('/api/world')
                print('assigned',start,ids,[(b['id'],b['city'],b['district']) for b in s['businesses'] if b['id']>=start],digest(db))
