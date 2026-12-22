"""Black-box R6 server; no network except the tested loopback listener."""
import argparse, contextlib, hashlib, json, os, socket, statistics, subprocess, sqlite3, tempfile, time
from pathlib import Path
from urllib.parse import urlencode
from probe_assert import checked_search,checked_surface
from urllib.error import HTTPError
from urllib.request import urlopen, Request

def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        return s.getsockname()[1]

def run(opt, seed):
    checks=[]; measures={}
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp); db=root/'world.db'; base=None
        subprocess.run([opt.stock,'new','--db',str(db),'--seed',str(seed),'--residents','8','--pack',opt.pack],check=True,stdout=subprocess.DEVNULL)
        @contextlib.contextmanager
        def host(hero=None, enabled=True):
            nonlocal base
            prior=base
            port=free_port();base='http://127.0.0.1:'+str(port)
            env=os.environ|{'AIWORLD_MIND':'mock','AIWORLD_CLUBS':str(int(enabled)),'AIWORLD_CLUB_HERO':str(hero or 0)}
            with (root/'log').open('ab') as log:
                p=subprocess.Popen([opt.server,'--db',str(db),'--pack',opt.pack,'--static',opt.viewer,'--port',str(port)],env=env,stdout=log,stderr=log)
                try:
                    for _ in range(200):
                        if p.poll() is not None:raise RuntimeError((root/'log').read_text()[-1800:])
                        try:read();break
                        except OSError:time.sleep(.05)
                    else:raise TimeoutError('server')
                    yield
                finally:
                    p.terminate();p.wait(10);base=prior
        def request(path,data=None):
            r=Request(base+path,data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json'})
            try:
                with urlopen(r,timeout=15) as f:return f.status,json.load(f)
            except HTTPError as e:
                return e.code,e.read().decode()
        def read(room=None):
            code,v=request('/api/clubs'+('' if room is None else '?room='+str(room)));assert code==200,(code,v);return v
        def body(op,**kw):
            v=read();return {'scope':v['scope'],'step':v['step']+1,'action':{'op':op,**kw}}
        def submit(op,**kw):
            code,v=request('/api/clubs',body(op,**kw));assert code==200 and v['applied'],(code,v)
        def must(label,value):assert value,label;checks.append(label)
        def clubs():return sqlite3.connect(db).execute("select count(*) from events where kind='club_move'").fetchone()[0]
        def sample(label):
            # 17 warm, serial loopback reads; not a performance comparison to a different endpoint.
            read(); samples=[]
            for _ in range(17):
                start=time.perf_counter_ns();d=read();samples.append((time.perf_counter_ns()-start)/1e6)
            samples.sort();measures[label]={'n':len(samples),'median_ms':round(statistics.median(samples),3),'max_ms':round(max(samples),3),'json_bytes':len(json.dumps(d,ensure_ascii=False,separators=(',',':')).encode())}
        with host(2,False):
            sample('disabled_before')
            must('legacy profile feature off',read()=={'enabled':False} and clubs()==0)
        with host(2):
            before=request('/api/world')[1];must('old save empty',not read()['joined']);submit('story')
            sample('enabled_after_story');d=read();must('story two personal invitations',len(d['invites'])==2)
            must('only public indexed',[v['room'] for v in d['search']]==[0])
            must('link preview not indexed',read(1)['open'] is not None)
            must('wrong-world bookmark denied',request('/api/clubs?room=1&world=other')[0]==409)
            link_scope=d['link_scope']
            must('invite not preview',read(3)['open'] is None)
            public=d['search'][0]['title'];private=next(i['title'] for i in d['invites'] if i['room']==3);marker='Маркер '+str(seed)
            submit('decline',room=2)
            retry=body('accept',room=3);must('accept',request('/api/clubs',retry)[1]['applied'])
            must('repeat no duplicate',not request('/api/clubs',retry)[1]['applied'])
            submit('discuss',room=3,text='Маркер '+str(seed));must('alias only',read(3)['open']['lines']==[{'by':'Голос 2','text':'Маркер '+str(seed)}])
            stale=body('discuss',room=3,text='старый')
            with sqlite3.connect(db) as c:
                seqs=c.execute("SELECT seq FROM events WHERE kind='club_move' AND json_extract(payload,'$.record.action.op')='discuss' AND json_extract(payload,'$.record.action.text')=?", (marker,)).fetchall()
                assert len(seqs)==1,seqs
                discussion_seq=seqs[0][0]
            assert (public,private)==('Городская афиша','Комната эха')
            with host():
                checked_search(lambda term:request('/api/clubs?'+urlencode({'q':term})),public,private,marker)
                must('observer public-positive, known title and actual private text excluded',True)
                must('observer no preview or notifications during membership',read(3)['open'] is None and read()['invites']==[])
                for surface in ['/api/events','/api/world','/api/news','/api/resident/2']:
                    path=surface if surface!='/api/events' else surface+'?after='+str(discussion_seq-1)+'&limit=1'
                    checked_surface(surface,request(path),marker,private,discussion_seq)
                    must('validated public '+surface,True)
            after=request('/api/world')[1];must('no unrelated sim effects',before==after)
            if opt.browser:
                from playwright.sync_api import sync_playwright
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(executable_path=opt.chromium,args=['--no-sandbox'])
                    try:
                        for width in [390,768,1440]:
                            page=browser.new_page(viewport={'width':width,'height':820})
                            page.goto(base+'/#/social');page.get_by_role('link',name='Кружки города').click()
                            link=page.get_by_role('link',name='Открыть страницу из письма');link.click()
                            page.get_by_role('heading',name='Малая сцена').wait_for()
                            must('scoped link '+str(width),'world=' in page.url and '#room=' in page.url)
                            page.reload();page.get_by_role('heading',name='Малая сцена').wait_for()
                            page.get_by_role('button',name='Назад к кружкам').click()
                            page.get_by_role('button',name='Комната эха',exact=True).click()
                            line=page.get_by_text('Голос 2: Маркер '+str(seed),exact=True);line.wait_for()
                            must('opened discussion immediately visible '+str(width),line.evaluate('e=>{const r=e.getBoundingClientRect();return r.top>=0 && r.bottom<=innerHeight}'))
                            if opt.shots:
                                out=Path(opt.shots);out.mkdir(parents=True,exist_ok=True);page.screenshot(path=str(out/f'club-discuss-{seed}-{width}.png'))
                            must('keyboard '+str(width),page.get_by_role('button',name='Назад к кружкам').is_enabled());page.get_by_role('button',name='Назад к кружкам').focus()
                            page.keyboard.press('Enter');page.get_by_role('button',name='Комната эха',exact=True).wait_for()
                            must('no overflow '+str(width),page.evaluate('document.body.scrollWidth<=innerWidth'))
                            if opt.shots:
                                out=Path(opt.shots);out.mkdir(parents=True,exist_ok=True);page.screenshot(path=str(out/f'clubs-{seed}-{width}.png'))
                            page.close()
                    finally:browser.close()
        with host(2):
            must('old standalone bookmark fails closed',request('/api/clubs?room=1&world='+link_scope)[0]==409)
            must('reload retains posts',read(3)['open']['lines'][0]['text']=='Маркер '+str(seed))
            must('stale world handle',request('/api/clubs',stale)[0]==409)
        with host(2):
            original=body('discuss',room=3,text='старые права')
            with host(1):
                submit('revoke',room=3,to=2);submit('invite',room=2,to=2)
            must('parallel reader fails closed',request('/api/clubs?room=3')[0]==409)
            must('parallel writer fails closed',request('/api/clubs',original)[0]==409)
        with host(2):
            must('revoke survives reopen',read(3)['open'] is None)
            must('revoke denies writes',request('/api/clubs',body('discuss',room=3,text='нет'))[0]==409)
            submit('accept',room=2);submit('leave',room=2);must('leave removes access',read(2)['open'] is None)
        with host(1):submit('invite',room=2,to=2);submit('close',room=3)
        with host(2):
            must('closure no preview',read(3)['open'] is None)
            expiry=next(v['until'] for v in read()['invites'] if v['room']==2)
            code,v=request('/api/run',{'days':1});must('R6 advances one day',code==200 and read()['now']==expiry)
            must('boundary pass expired',not read()['invites'] and request('/api/clubs',body('accept',room=2))[0]==409)
        with host():
            d=read();must('observer cannot write',not d['invites'] and request('/api/clubs',{'scope':d['scope'],'step':1,'action':{'op':'story'}})[0]==403)
            must('observer sees no private preview',read(2)['open'] is None)
        with host(2,False):must('disable does not erase events',read()=={'enabled':False} and clubs()==10)
        with sqlite3.connect(db) as ledger:
            raw=list(ledger.execute('SELECT seq,t,kind,subject,payload FROM events ORDER BY seq'))
        journal=hashlib.sha256(json.dumps(raw,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
        return {'seed':seed,'journal_sha256':journal,'journal_events':len(raw),'checks':checks,'count':len(checks),'club_events':clubs(),'sqlite_bytes':db.stat().st_size,'reads':measures}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('stock','server','pack','viewer'):p.add_argument('--'+k,required=True)
    p.add_argument('--seeds',type=int,nargs='+',default=[16401,16437]);p.add_argument('--browser',action='store_true');p.add_argument('--shots');p.add_argument('--chromium',default='/usr/bin/chromium')
    opt=p.parse_args()
    for i,seed in enumerate(opt.seeds):
        result=run(opt,seed)
        if i==0:
            repeat=run(argparse.Namespace(**(vars(opt)|{'browser':False,'shots':None})),seed)
            assert result['journal_sha256']==repeat['journal_sha256'],(result['journal_sha256'],repeat['journal_sha256'])
            result['same_seed_fresh_repetition']={'sha256':repeat['journal_sha256'],'events':repeat['journal_events'],'checks':repeat['count']}
        print(json.dumps(result,ensure_ascii=False),flush=True)

