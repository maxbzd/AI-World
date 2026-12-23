#!/usr/bin/env python3
"""Black-box audit of local fictional R6. Never pass an existing player profile."""
import sys
import argparse, concurrent.futures, hashlib, json, os, socket, sqlite3, subprocess, tempfile, time
from contextlib import contextmanager, closing
from decimal import Decimal
from datetime import datetime, timedelta
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

def need(ok, name):
    if not ok: raise ValueError(name)

def digest(x):
    return hashlib.sha256(json.dumps(x,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def sha(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def journal(path):
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        return db.execute('select seq,t,kind,subject,payload from events order by seq').fetchall()

@contextmanager
def desktop(binary,home,data):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
    base=f'http://127.0.0.1:{port}'
    proc=subprocess.Popen([binary,'--no-browser','--data',data,'--port',str(port)],env={**os.environ,'AIWORLD_HOME':str(home),'TOKIO_WORKER_THREADS':'2'},cwd=home,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    def fetch(path,payload=None,want=200,method=None):
        req=Request(base+path,method=method,data=json.dumps(payload).encode() if payload is not None else None,headers={'Content-Type':'application/json','X-AIWorld':'1'})
        try:
            with urlopen(req,timeout=45) as res: status=res.status; raw=res.read()
        except HTTPError as e: status=e.code; raw=e.read()
        if want is None: return status
        need(status==want,f'{path}: {status} != {want}'); return (decode_event_json(raw) if path.startswith('/api/events?') else json.loads(raw)) if status==200 else None
    try:
        for _ in range(150):
            try: fetch('/app/api/ping'); break
            except URLError:
                need(proc.poll() is None,'desktop exited'); time.sleep(.05)
        else: raise TimeoutError('desktop startup')
        yield fetch,base
    finally:
        proc.terminate()
        try: proc.wait(timeout=10)
        except subprocess.TimeoutExpired: proc.kill();proc.wait()

def decode_event_json(raw):
    """Keep exact JSON numbers; reject ambiguous duplicate keys and non-JSON constants."""
    def obj(pairs):
        out={}
        for key,value in pairs:
            need(key not in out,'duplicate key in event JSON')
            out[key]=value
        return out
    def bad_constant(_):
        raise ValueError('non-finite event JSON number')
    return json.loads(raw,parse_float=Decimal,object_pairs_hook=obj,parse_constant=bad_constant)

def public_payload(raw):
    """Replay-private discovery.event is excluded by the public event contract.
    Every other field remains authoritative, including the discovery type and actor.
    Derive the projection only from the stored event, not from any client fields.
    """
    value=decode_event_json(raw)
    count=0
    actions=value.get('actions') if isinstance(value,dict) else None
    records=[value]+(actions if isinstance(actions,list) else [])
    for record in records:
        effects=record.get('effects') if isinstance(record,dict) else None
        if not isinstance(effects,list): continue
        for pair in effects:
            if not isinstance(pair,list) or len(pair)<2: continue
            change=pair[1]
            if isinstance(change,dict) and change.get('type')=='discovery' and 'event' in change:
                del change['event']
                count+=1
    return value,count

def same_json(expected,actual):
    # Python's ordinary equality would regard booleans as integers and sometimes
    # round distant integers to the same binary float. Compare exact JSON numbers
    # as numbers (1 and 1.0 are equal), with bool/null/string distinguished.
    if isinstance(expected,bool) or isinstance(actual,bool):
        return type(expected) is type(actual) and expected==actual
    if isinstance(expected,(int,float,Decimal)) and isinstance(actual,(int,float,Decimal)):
        x,y=Decimal(str(expected)),Decimal(str(actual))
        return x.is_finite() and y.is_finite() and x==y
    if type(expected) is not type(actual): return False
    if isinstance(expected,dict):
        return expected.keys()==actual.keys() and all(same_json(v,actual[k]) for k,v in expected.items())
    if isinstance(expected,list):
        return len(expected)==len(actual) and all(same_json(x,y) for x,y in zip(expected,actual))
    return expected==actual

def event_date(t):
    """Expected public calendar date from SQLite minutes, not the server's date."""
    need(type(t) is int,'invalid stored minute')
    try:
        moment=datetime(2019,1,1)+timedelta(minutes=t)
    except OverflowError as exc:
        raise ValueError('stored minute outside supported audit calendar') from exc
    return (f'{moment.year:04}-{moment.month:02}-{moment.day:02} '
            f'{moment.hour:02}:{moment.minute:02}')

def match_feed(entries,page,*,head_seq=None,after=0):
    need(isinstance(page,dict) and set(page)=={'events','last_seq','head_seq'} and
         isinstance(page['events'],list),'unexpected page envelope')
    need(len(page['events'])==len(entries),'incomplete feed')
    need(bool(entries) or (head_seq is not None and after==head_seq),'unexpected empty feed')
    expected_head=entries[-1][0] if head_seq is None else head_seq
    expected_last=entries[-1][0] if entries else after
    need(type(page.get('head_seq')) is int and type(page.get('last_seq')) is int and
         page['head_seq']==expected_head and page['last_seq']==expected_last,'cursor mismatch')
    redactions=0
    for row,event in zip(entries,page['events']):
        need(isinstance(event,dict) and set(event)=={'seq','t','date','kind','subject','payload'},
             f'unexpected event envelope at seq {row[0]}')
        need(type(event['seq']) is int and type(event['t']) is int and type(event['kind']) is str and
             (event['subject'] is None or type(event['subject']) is int),
             f'event metadata type mismatch at seq {row[0]}')
        need(same_json(list(row[:4]),[event[k] for k in ('seq','t','kind','subject')]),
             f'feed row mismatch at seq {row[0]}')
        need(event['date']==event_date(row[1]),f'feed calendar date mismatch at seq {row[0]}')
        expected,count=public_payload(row[4])
        need(same_json(expected,event['payload']),f'feed payload mismatch at seq {row[0]} ({row[2]})')
        redactions+=count
    return redactions

def verify_feed(fetch,entries,limit=7):
    need(bool(entries) and type(limit) is int and 1<=limit<=5000,'invalid feed verification')
    head=entries[-1][0]
    cursor=0
    count=0
    pages=0
    for offset in range(0,len(entries),limit):
        expected=entries[offset:offset+limit]
        page=fetch(f'/api/events?after={cursor}&limit={limit}')
        count+=match_feed(expected,page,head_seq=head,after=cursor)
        cursor=expected[-1][0]
        pages+=1
    match_feed([],fetch(f'/api/events?after={cursor}&limit={limit}'),head_seq=head,after=cursor)
    return {'events':len(entries),'pages':pages+1,'kinds':sorted({r[2] for r in entries}),
            'replay_private_redactions':count}

def cents(n):
    v=Decimal(str(n))*100
    need(v==v.to_integral_value(),'fraction of kopeck')
    return int(v)

def check_wallet(before,after,actor,delta):
    need(before.keys()==after.keys() and actor in before,'roster changed')
    need(all(after[k]-before[k]==(delta if k==actor else 0) for k in before),'cash mismatch')

def check_turn(row,actor,choice):
    data=json.loads(row[4])
    need(row[2:4]==('effects',actor) and data['id']==actor,'turn anchor')
    need(data['effects']==[[actor,{'type':'life','record':{'change':'turn','choice':choice}}]],'different turn/extra effects')

def pack_hash(home):
    root=home/'data/world/kyiv-2019'
    files=sorted(p for p in root.rglob('*') if p.is_file())
    need(files,'empty city pack')
    return digest([[str(p.relative_to(root)),sha(p)] for p in files]+[[n,sha(root.parent/n)] for n in ('migration.toml','start_cities.toml') if (root.parent/n).is_file()])

def anchored_inputs(directory):
    manifest={"privacycheck.py":"f008eb08c557163cf3065266399a280f6eb79919","integrity185.py":"4b499c714ea9a1f6db7240bad10949092fc51eb3","observe.py":"4c910dbe1c11c3b1a2c01bbcbe17160139b439d0","endurance.py":"3de3c89b321380d91372c0e15819979f8fdbcf6d"}
    for name,want in manifest.items():
        b=(directory/name).read_bytes()
        need(hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==want,'wrong input '+name)
    return manifest

def readers(directory,save,seed):
    blobs=anchored_inputs(directory)
    def read(name,argv,rc):
        p=subprocess.run([sys.executable,'-B',directory/name,*argv],capture_output=True,text=True)
        need(p.returncode==rc,'dependency '+name+' exit '+str(p.returncode))
        return json.loads(p.stdout)
    a=read('privacycheck.py',['--seed',str(seed)],0)
    need(a['passed'] and a['all_mutations_rejected'] and a['month_accepted'] is False,'privacy calibration')
    b=read('integrity185.py',[save],2)
    need(b['status']=='unverified' and b['reason']=='independent_witness_required' and b['rows']==len(journal(save)) and b['licensing_rows']==0,'empty economy falsely accepted')
    c=read('observe.py',[save],0)
    need(c['initial_residents']==10 and c['minute']==7*1440,'endurance counters')
    return {'blobs':blobs,'synthetic_privacy_controls':len(a['mutations']),'economic_observation':b,'endurance_on_actual_save':{k:c[k] for k in ('minute','initial_residents','actual_posts')},'shared_month_accepted':False}

def run(binary,home,tmp,seed,chromium=None,width=390,oldcli=None,inputs=None):
    data=tmp/'data';data.mkdir()
    (data/'settings.json').write_text('{"mode":"mock","check_updates":false}')
    out={'seed':seed,'binary_sha256':sha(binary),'city_pack_sha256':pack_hash(home),'violations':[],'checks':[],'candidate_accepted':False,'scope':'local desktop and read-only input readers'}
    def db(w): return data/'worlds'/w/'world.db'
    def cash(c):
        rs=c('/api/world')['residents']; return {r['id']:cents(r['cash_uah']) for r in rs}
    def openworld(c,w): c('/app/api/worlds/'+w+'/open',{})
    out['full_feed_checks']={}
    def full_feed(label,c,w,known):
        need(journal(db(w))==known,f'{label}: pre-feed journal changed')
        out['full_feed_checks'][label]=verify_feed(c,known)
        need(journal(db(w))==known,f'{label}: feed changed journal')
    with desktop(binary,home,data) as (c,base):
        c('/app/api/worlds',{'residents':1,'name':'invalid'},400)
        need(not c('/app/api/worlds')['worlds'],'invalid world created')
        source=c('/app/api/worlds',{'name':'Audit source','seed':seed,'residents':10,'studio':False})['id']
        orig=journal(db(source)); need(orig and c('/api/world')['world_id']==source,'world mismatch')
        full_feed('fresh',c,source,orig)
        out['form_waitlist']={'read_status':c('/api/forms',want=None),'admission_tested':False,'positions_tested':False}
        wallets=cash(c)
        for candidate in wallets:
            card=c(f'/api/resident/{candidate}')
            if card['personal']['enabled']:break
        else:raise ValueError('no available resident')
        actor=candidate
        need(journal(db(source))==orig,'view or dossier wrote events')
        c('/app/api/worlds/'+source,want=400,method='DELETE');need(journal(db(source))==orig and c('/app/api/worlds')['current']==source,'refused active removal changed save')
        if out['form_waitlist']['read_status']!=200:
            out['violations'].append({'id':'waitlist-route-unavailable','http':out['form_waitlist']['read_status'],'owner':'component 104 not integrated'})
        out['checks']+=['invalid refused','active removal refused','source world id','full public feed + cursor','read only']
        opt=c('/app/api/worlds',{'name':'Audit deferred','seed':seed+1,'residents':10,'open':False})
        curr=c('/app/api/worlds')['current']
        if opt['opened']!=(curr==opt['id']):
            out['violations'].append({'id':'opened-receipt','opened':opt['opened'],'selected_new':curr==opt['id']})
        need(curr==source,'deferred creation switched worlds')
        copy=c('/app/api/worlds/'+source+'/duplicate',{'name':'Audit copy','reseed':False})['id']
        need(copy!=source and journal(db(copy))==orig,'copy is not an exact journal')
        openworld(c,copy)
        before=cash(c);need(before==wallets,'copy roster or balance differs')
        pay={'targets':[actor],'ops':[{'op':'add_cash','uah':12.34}],'note':'fictional audit'}
        receipt=c('/api/god',pay); after=cash(c)
        check_wallet(before,after,actor,1234)
        r=journal(db(copy)); need(r[:-1]==orig and r[-1][2]=='god' and receipt['touched']==1,'missing cash source')
        persisted=json.loads(r[-1][4])
        need(persisted['targets']==[actor] and cents(persisted['ops'][0]['uah'])==1234,'receipt mismatch')
        c('/api/god',{**pay,'targets':[999999]},400);need(journal(db(copy))==r,'invalid target changed save')
        card=c(f'/api/resident/{actor}');activity=next(x['id'] for x in card['personal']['activities'] if x['id']=='book')
        action={'activity':activity,'subject':'planning'}
        turn=f'/api/resident/{actor}/turn'
        c(turn,{'choice':{'activity':'audit-nonexistent'}},400); need(journal(db(copy))==r,'invalid choice changed save')
        pending=c(turn,{'choice':action})['personal']['pending'];need(pending['activity']==activity and pending['subject']=='planning','turn not pending')
        need(cash(c)==after,'enqueuing charged before execution')
        after_queue=journal(db(copy));need(after_queue[:-1]==r and after_queue[-1][2]=='effects','missing turn source')
        check_turn(after_queue[-1],actor,pending)
        full_feed('copy_queued',c,copy,after_queue)
        out['wallet']={'actor':actor,'before_minor':before[actor],'after_minor':after[actor],'source_seq':r[-1][0]}
        out['queue']={'queued_at':after_queue[-1][0],'requested':activity,'subject':'planning','immediate_charge':0}
        out['checks']+=['copy journal','wallet diff entire roster','money event target + amount','invalid target refused','queued not executed','invalid choice refused']
        if chromium:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path=str(chromium),args=['--no-sandbox','--disable-dev-shm-usage','--disable-gpu','--disable-background-networking'])
                try:
                    pg=browser.new_page(viewport={'width':width,'height':870});pg.set_default_timeout(15000)
                    pg.route('**/*',lambda rt:rt.continue_() if rt.request.url.startswith((base+'/','data:','blob:')) else rt.abort())
                    pg.goto(base+'/menu/'); button=pg.locator('button[data-go="worlds"]').first;button.focus();button.press('Enter')
                    row=pg.locator(f'[data-id="{copy}"]').first;row.wait_for()
                    need('Audit copy' in row.inner_text(),'UI world mismatch')
                    pg.screenshot(path=str(tmp/f'worlds-{width}.jpg'),type='jpeg',quality=70)
                    row.locator('[data-a="play"]').click();pg.wait_for_url(base+'/**');pg.wait_for_selector('#play-tabs')
                    need(c('/api/world')['world_id']==copy and journal(db(copy))==after_queue,'UI open changed journal/world')
                    pg.goto(base+'/#/people?r='+str(actor))
                    pg.locator('button[data-tab="turn"]').first.click()
                    marker=pg.locator('.turn-note').filter(has=pg.locator('[data-turn="cancel"]'))
                    need('Запланировано' in marker.inner_text() and 'Почитать книгу' in marker.inner_text(),'actual UI does not show queued book')
                    need(pg.locator('[data-pick="subject"]').input_value()=='planning','wrong queued subject in UI')
                    marker.scroll_into_view_if_needed()
                    pg.screenshot(path=str(tmp/f'turn-{width}.jpg'),type='jpeg',quality=70)
                    need(journal(db(copy))==after_queue,'turn UI view appended action')
                    out['checks'].append(f'Chromium keyboard menu, open + queued book {width}px')
                finally: browser.close()
    with desktop(binary,home,data) as (c,_):
        openworld(c,copy);need(cash(c)==after and journal(db(copy))==after_queue,'restart changed money or journal')
        need(c(f'/api/resident/{actor}')['personal']['pending']==pending,'restart lost pending choice')
        full_feed('copy_restored',c,copy,after_queue)
        out['queue']['restart']=True
        out['queue']['queue_type']='next personal activity, not a marketplace waitlist'
        need(c(turn,{'choice':None})['personal']['pending'] is None,'cancel failed')
        need(cash(c)==after,'cancel charged')
        after_cancel=journal(db(copy));need(after_cancel[:-1]==after_queue,'cancel changed history');check_turn(after_cancel[-1],actor,None)
        full_feed('copy_cancelled',c,copy,after_cancel)
        openworld(c,source);need(cash(c)==wallets and journal(db(source))==orig,'copy changed source')
        full_feed('source_restored',c,source,orig)
        def fork(i):return c('/app/api/worlds/'+source+'/duplicate',{'name':f'Audit branch {i}','reseed':True})['id']
        with concurrent.futures.ThreadPoolExecutor(2) as pool: branches=list(pool.map(fork,(1,2)))
        need(len(set(branches))==2,'forks share ID')
        seeds=[];futures=[]
        for w in branches:
            j=journal(db(w));need(j[:-1]==orig and j[-1][2]=='reseeded','branch did not preserve history')
            seeds.append(json.loads(j[-1][4])['seed'])
            openworld(c,w);c('/api/run',{'days':7})
            later=journal(db(w));need(len(later)>len(j),'no later events')
            full_feed(f'branch_{len(futures)+1}',c,w,later)
            futures.append(digest(later[len(j):]))
        comparison=c(f'/app/api/compare/{branches[0]}/{branches[1]}')
        need(comparison['shared']==len(wallets) and len(comparison['rows'])>=len(wallets),'incomplete matched cohort')
        if seeds[0]==seeds[1]:
            need(comparison['split'] is None and all(row['left']==row['right'] for row in comparison['rows']),'compare disagrees with identical trajectories')
        out['branch']={'compared_founders':comparison['shared'],'display_split':comparison['split'],'seeds':seeds,'future_digests':futures,'source_rows':len(orig)}
        if seeds[0]==seeds[1] and futures[0]==futures[1]:out['violations'].append({'id':'same-future','different_destinations':True})
        need(journal(db(source))==orig,'fork changed source')
        out['checks']+=['restart pending + cash','cancel no charge','source unchanged','fork provenance + actual run']
    if oldcli:
        legacy=db(opt['id'])
        # This synthetic envelope is closed. Make an independent *older engine* DB in scratch,
        # then replace only its placeholder, never a player save. Preserve the original as control.
        oldpath=tmp/'baseline.db';pack=home/'data/world/kyiv-2019'
        for args in (['new','--seed',str(seed+1),'--residents','10'],['run','--days','7']):
            subprocess.run([oldcli,*args,'--db',oldpath,'--pack',pack],cwd=home,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        prior=journal(oldpath)
        with closing(sqlite3.connect(oldpath.resolve().as_uri()+'?mode=ro',uri=True)) as s, closing(sqlite3.connect(legacy)) as d:s.backup(d)
        with desktop(binary,home,data) as (c,_):
            openworld(c,opt['id']);full_feed('legacy_restored',c,opt['id'],prior)
            oldcash=cash(c);need(len(oldcash)==10,'older population')
        if inputs:out['dependency_checks']=readers(inputs,oldpath,seed)
        out['legacy']={'cli_sha256':sha(oldcli),'rows':len(prior),'digest':digest(prior),'reopened':True}
    return out

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--binary',required=True,type=Path);a.add_argument('--home',required=True,type=Path);a.add_argument('--seed',required=True,type=int);a.add_argument('--oldcli',type=Path);a.add_argument('--chromium',type=Path);a.add_argument('--width',type=int,choices=[390,768,1440],default=390);a.add_argument('--out',required=True,type=Path)
    a.add_argument('--inputs',type=Path)
    x=a.parse_args();need(not x.inputs or x.oldcli,'inputs need --oldcli');x.out.mkdir(parents=True,exist_ok=False)
    import shutil
    with tempfile.TemporaryDirectory(prefix='isolated-',dir=x.out) as tmp:
        tmp=Path(tmp);result=run(x.binary.resolve(),x.home.resolve(),tmp,x.seed,x.chromium,x.width,x.oldcli,x.inputs)
        for img in tmp.glob('*.jpg'):shutil.copyfile(img,x.out/img.name)
    (x.out/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(result,ensure_ascii=False));raise SystemExit(2 if result['violations'] else 0)
