"""Local test driver only: external customers, providers and live jobs are out of scope."""
import hashlib,json,os,secrets,socket,sqlite3,subprocess,sys,threading,time
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from tiny228 import load,need,h
HERE=Path(__file__).resolve().parent
def canon(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
def save(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n')
def filehash(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def digest_db(p):
    with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True) as c:
        g=hashlib.sha256()
        for row in c.iterdump():g.update(row.encode()+b'\n')
        return g.hexdigest()
def exercise(d,out,exe,game):
    sys.path[:0]=[str(d/'host'),str(d/'tiny')]
    import serve
    rec=json.loads((d/'boundary/offline-receipt.json').read_bytes());need(not rec['cloud_admission'] and rec['real_remote_jobs']==rec['real_spend']==0,'external boundary')
    subprocess.run([sys.executable,'-B',HERE/'transport_test.py',d/'host'],check=True)
    subprocess.run([sys.executable,'-B',d/'functional/test213.py',d/'functional',d/'corpus'],check=True)
    subprocess.run([sys.executable,'-B','-m','unittest','test230'],cwd=d/'stats',check=True)
    # Install seeded random fixture to disk, then load via offline Transformers; never publish weights.
    snap=d/'miniature';subprocess.run([sys.executable,'-B',HERE/'tiny228.py','install',d,snap],check=True)
    ticket=secrets.token_hex(24);sent=[];codes=[];raw=[];errors=[]
    class Once:
        def take(self):
            if not hasattr(self,'real'):self.real=serve.Ticket(d/'local.db',3)
            return self.real.take()
    def run(msgs,limit):
        # Append original tokens/text before the upstream host validates or the game falls back.
        if not sent:sent.append(msgs);(d/'messages.json').write_bytes(canon(msgs))
        subprocess.run([sys.executable,'-B',HERE/'tiny228.py','one',d,snap,d/'messages.json',d/'one.json'],check=True)
        x=json.loads((d/'one.json').read_bytes());raw.append(x);save(out/'pre-fallback.json',raw)
        if not x['eos']:raise ValueError('unfinished')
        return x['text']
    class State(serve.State):
        def post(self,body):
            code,b=super().post(body);codes.append(code);return code,b
    s=State('mind205-base',ticket,Once(),lambda:run);host=serve.setup(0,s)
    t=threading.Thread(target=host.serve_forever,daemon=True);t.start()
    with socket.socket() as a:a.bind(('127.0.0.1',0));port=a.getsockname()[1]
    data=d/'game-data';data.mkdir();save(data/'settings.json',dict(mode='mock',check_updates=False))
    env=dict(os.environ,AIWORLD_HOME=str(game),AIWORLD_NO_BROWSER='1')
    def api(path,body=None):
        req=Request('http://127.0.0.1:'+str(port)+path,data=canon(body) if body is not None else None,headers={'X-AIWorld':'1','Content-Type':'application/json'})
        with urlopen(req,timeout=90) as r:return json.load(r)
    with (d/'desktop.log').open('w') as f:
        desk=subprocess.Popen([exe,'--no-browser','--data',data,'--port',str(port),'--session-settings'],stdout=f,stderr=subprocess.STDOUT,env=env)
        try:
            for _ in range(150):
                try:
                    if api('/app/api/ping')['pid']==desk.pid:break
                except OSError:pass
                time.sleep(.1)
            else:raise RuntimeError('Desktop did not start')
            api('/app/api/settings',dict(mode='mock',check_updates=False))
            world=api('/app/api/worlds',dict(seed=22801,residents=5,name='Synthetic 228',open=True));need(world['opened'],'create '+str(world));parent=world['id']
            cp=api('/app/api/worlds/'+parent+'/duplicate',{'name':'Synthetic copy 228','reseed':False})['id'];need(cp!=parent,'copy')
            api('/app/api/world/close',{});db=next(data.rglob(parent+'/world.db'));initial=digest_db(db)
            api('/app/api/settings',dict(mode='models',parallel=0,check_updates=False,custom=[dict(name='mind205-base',model='mind205-base',base_url='http://127.0.0.1:'+str(host.server_port)+'/v1',rpm=600)],keys={'CUSTOM_MIND205_BASE_API_KEY':ticket},enabled=['mind205-base']))
            api('/app/api/worlds/'+cp+'/open',{});before=api('/api/world');need(before['world_id']==cp,'wrong save')
            try:run1=api('/api/run',{'days':1})
            except HTTPError as e:run1={'http_status':e.code}
            need(len(sent)==len(raw)==1 and codes.count(422)==1,'no single raw rejected model result: '+str(codes[:10]))
            after=api('/api/world');need(after['world_id']==cp,'copy changed')
            print('game request finished',codes[:5],flush=True)
            n=len(codes);api('/app/api/settings',dict(mode='mock',parallel=0,custom=[],enabled=[],check_updates=False))
            api('/app/api/world/close',{});api('/app/api/worlds/'+cp+'/open',{});reset=api('/api/run',{'days':1})
            need(reset['to']>reset['from'] and len(codes)==n,'rollback not offline')
            api('/app/api/world/close',{});need(initial==digest_db(db),'parent SQL changed')
            api('/app/api/worlds/'+parent+'/open',{});need(api('/api/world')['world_id']==parent,'parent reopen failed')
        finally:
            desk.terminate()
            try:desk.wait(timeout=10)
            except subprocess.TimeoutExpired:desk.kill();desk.wait()
            host.shutdown();host.server_close();t.join(3)
    save(out/'game.json',dict(kind='real Linux Desktop on synthetic save; random miniature only',binary_sha256=filehash(exe),checkpoint_sha256=h((snap/'model.safetensors').read_bytes()),synthetic_seed=22801,synthetic_population=5,isolated_copy=True,parent_before_after_sql_sha256=initial,parent_reopened=True,provider_http_codes=codes,originals=len(raw),actor='random-Qwen3-tiny',game_valid=0,simulation=run1,after_no_models=reset,raw_before_fallback=True,additional_calls_in_mock=0,live_load_seconds=raw[0]['load_seconds'],observation_sha256=h(canon(sent[0])),remote_jobs=0))
def orchestrate(d,out,exe,game):
    subprocess.run([sys.executable,'-B',__file__,'--world',d,out,exe,game],check=True)
    for mode in ('fp32','qint8'):
        subprocess.run([sys.executable,'-B',HERE/'tiny228.py',d,d/'miniature',mode,d/'messages.json',out/(mode+'.json')],check=True)
    a,b=[json.loads((out/(m+'.json')).read_bytes()) for m in ('fp32','qint8')]
    need(a['input_sha256']==b['input_sha256']==h((d/'messages.json').read_bytes()),'unequal observations')
    need(json.loads((out/'pre-fallback.json').read_bytes())[0]['token_ids']==a['runs'][0]['token_ids'],'live vs replay mismatch')
if __name__=='__main__':
    if sys.argv[1]=='--world':exercise(*map(Path,sys.argv[2:]))
    else:orchestrate(*map(Path,sys.argv[1:]))
