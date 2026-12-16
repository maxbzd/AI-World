"""Headless Desktop over real localhost, with disposable R6 worlds and no personal data."""
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import hashlib
import json
import os
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import time


class Desktop:
    def __init__(self, port, pid):
        self.base = f'http://127.0.0.1:{port}'
        self.pid = pid

    def api(self, path, data=None, wid=None, status=200):
        assert path.startswith('/') and not path.startswith('//')
        headers = {'X-AIWorld':'1', 'Content-Type':'application/json'}
        if wid is not None:
            headers['X-AIWorld-World'] = wid
        req = Request(self.base+path, None if data is None else json.dumps(data).encode(), headers)
        try:
            with urlopen(req, timeout=60) as response:
                assert response.status == status, (path,response.status,status)
                if path.startswith('/api/search'):
                    assert response.headers.get('Cache-Control') == 'no-store'
                return json.load(response)
        except HTTPError as e:
            assert e.code == status, (path, e.code, e.read()[:250])
            return e.read()

    def peak(self):
        for line in Path(f'/proc/{self.pid}/status').read_text().splitlines():
            if line.startswith('VmHWM:'):
                return int(line.split()[1])
        raise RuntimeError('No process RSS')

    def create(self, seed):
        res = self.api('/app/api/worlds', dict(seed=seed,residents=60,name=f'Тест {seed}'))
        assert res['opened']
        elapsed = self.advance(7)
        world = self.api('/api/world')
        assert world['world_id']==res['id'] and world['seed']==seed
        assert world['now_minutes']==10080 and len(world['posts'])>=2
        return res['id'],elapsed

    def open(self,wid):
        self.api('/app/api/worlds/'+wid+'/open', {})
        assert self.api('/api/world')['world_id']==wid

    def advance(self,days):
        start=time.perf_counter()
        self.api('/api/run',dict(days=days))
        return round((time.perf_counter()-start)*1000,2)

    def ledger(self):
        world=self.api('/api/world')
        events=[]
        while True:
            page=self.api('/api/events?after='+str(len(events))+'&limit=500')
            events.extend(page['events'])
            if len(events)==page['head_seq']:
                break
            assert page['events'] and len(events)<page['head_seq']<25000
        assert all(e['seq']==i for i,e in enumerate(events,1))
        wallets=[(r['id'],round(r['cash_uah']*100)) for r in world['residents']]
        snap=dict(digest=world['digest'], head=len(events), journal=sha(events),
                  wallets=sha(wallets), total_minor=sum(n for _,n in wallets),
                  minute=world['now_minutes'],posts=len(world['posts']))
        return snap, events


def sha(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True).encode()).hexdigest()


@contextmanager
def desktop(binary, data, on=True, home=None):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    cmd=[str(Path(binary).resolve()),'--no-browser','--port',str(port),'--data',str(data)]
    env=dict(os.environ, AIWORLD_HOME=str(home or Path.cwd()),AIWORLD_SEARCH109='1' if on else '0',
             AIWORLD_SOCIAL='OFF')
    proc=subprocess.Popen(cmd,env=env,stdout=subprocess.DEVNULL)
    app=Desktop(port,proc.pid)
    try:
        for _ in range(150):
            if proc.poll() is not None:
                raise RuntimeError('Desktop failed to start')
            try:
                app.api('/app/api/state')
                break
            except OSError:
                time.sleep(.1)
        else:
            raise TimeoutError('Desktop unavailable')
        yield app
    finally:
        proc.terminate()
        proc.wait(timeout=15)


def confirmed(snapshot,ledger,events,wid,source):
    docs=snapshot['documents']
    assert 0<len(docs)<=60 and len(docs)==ledger['posts']
    assert snapshot['revision']==ledger['head'] and snapshot['source']==source
    assert snapshot['world_id']==wid and snapshot['now_minute']==ledger['minute']
    for d in docs:
        t=d['target']
        assert t['world_id']==wid and t['app_id']==8 and t['version']==1 and t['kind']=='post'
        assert d['public_context'] and d['listed'] and d['visibility']=='public'
        assert d['status']=='live' and d['expires_minute'] is None
        e=events[d['source_seq']-1]
        assert e['kind']=='action_resolved' and e['subject']==d['author']
        assert e['t']==d['published_minute']<=ledger['minute']
        proofs=[(who,fx) for a in e['payload']['actions'] if a['ok']
                for who,fx in a['effects'] if fx['type']=='post' and fx['id']==t['id']]
        assert len(proofs)==1 and proofs[0][0]==d['author']
        assert proofs[0][1]['text']==d['text'] and proofs[0][1]['topic']==d['title']


def check(stock, binary, source, seed):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        with desktop(stock,root/'base',False) as app:
            wid, seven=app.create(seed)
            before,events=app.ledger()
            assert 'search109' not in app.api('/api/world')
            app.api('/api/search',wid=wid,status=404)
            app.api('/app/api/world/close',{})
        for sub in ('control','on','off'):
            shutil.copytree(root/'base',root/sub)
        with desktop(stock,root/'control',False) as app:
            app.open(wid)
            assert app.ledger()[0]==before
            control_time=app.advance(1)
            next_day=app.ledger()[0]
            stock_peak=app.peak()
        with desktop(binary,root/'off',False) as app:
            app.open(wid)
            assert 'search109' not in app.api('/api/world')
            app.api('/api/search',wid=wid,status=404)
            app.api('/api/search/scope',wid=wid,status=404)
            assert app.ledger()[0]==before
            off_time=app.advance(1)
            assert app.ledger()[0]==next_day
        with desktop(binary,root/'on') as app:
            app.open(wid)
            assert app.api('/api/world')['search109']
            assert app.ledger()[0]==before
            app.api('/api/search',wid='same-seed-other-world',status=409)
            app.api('/api/search',status=409)
            app.api('/api/search/scope',wid='other',status=409)
            snapshot=app.api('/api/search',wid=wid)
            confirmed(snapshot,before,events,wid,source)
            times=[]
            for _ in range(7):
                start=time.perf_counter()
                assert app.api('/api/search',wid=wid)==snapshot
                times.append((time.perf_counter()-start)*1000)
            assert app.ledger()[0]==before
            # Terminate app with the profile open. No search migration on disk.
        with desktop(binary,root/'on') as app:
            app.open(wid)
            assert app.api('/api/search',wid=wid)==snapshot
            assert app.ledger()[0]==before
            on_time=app.advance(1)
            assert app.ledger()[0]==next_day
            assert app.api('/api/search/scope',wid=wid)['revision']==next_day['head']
            peak=app.peak()
            new=app.api('/app/api/worlds/'+wid+'/duplicate',dict(name='Другая копия',reseed=False))
            assert new['id']!=wid
            app.open(new['id'])
            app.api('/api/search',wid=wid,status=409)
            copy=app.api('/api/search',wid=new['id'])
            assert copy['documents'] and all(d['target']['world_id']==new['id'] for d in copy['documents'])
        with desktop(binary,root/'replay') as app:
            other,again=app.create(seed)
            assert before==app.ledger()[0]
            another=app.api('/api/search',wid=other)
            ref=lambda s:[(d['target']['id'],d['source_seq'],d['text'],d['author']) for d in s['documents']]
            assert ref(snapshot)==ref(another)
        doc=snapshot['documents'][0]
        return dict(seed=seed,world_id=wid,source=source,first=doc['target'],author=doc['author'],
                    source_seq=doc['source_seq'],before=before,next_day=next_day,
                    stock_seven_ms=seven,replay_seven_ms=again,day_stock_off_on_ms=[control_time,off_time,on_time],
                    peak_stock_on_KiB=[stock_peak,peak],api_p50_ms=round(statistics.median(times),3),
                    api_max_ms=round(max(times),3),api_json_utf8_bytes=len(json.dumps(snapshot,
                    ensure_ascii=False,separators=(',',':')).encode()),confirmed=len(snapshot['documents']),
                    restart=True,repeat=True,off_equal=True,copy_isolated=True)


if __name__=='__main__':
    stock,binary,source,*seeds=sys.argv[1:]
    assert seeds and source in ('r6','index108')
    for seed in seeds:
        print(json.dumps(check(stock,binary,source,int(seed))),flush=True)
