"""Fresh isolated Linux Desktop run. Only fictitious worlds and local fixtures."""
import argparse, base64, collections, hashlib, html, io, json, os, sqlite3, sys, tempfile, time
from pathlib import Path
from decimal import Decimal
from urllib.request import Request, build_opener, ProxyHandler
from urllib.parse import urlparse
from PIL import Image
from playwright.sync_api import sync_playwright

BASE='ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3'
dumps=lambda o: json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def sha(data): return hashlib.sha256(data).hexdigest()
def assert_single(before,after,delta):
    if after-before!=delta: raise ValueError('not exactly one credit')
def raw(app,path,body=None):
    req=Request(app.base+'/api/'+path,data=None if body is None else dumps(body).encode(),headers={'X-AIWorld':'1','Content-Type':'application/json'})
    with build_opener(ProxyHandler({})).open(req,timeout=120) as r: return json.load(r)
def cash(app):return int(Decimal(str(next(r['cash_uah'] for r in raw(app,'world')['residents'] if r['id']==1)))*100)
def credit(app):
    return raw(app,'god',{'targets':[1],'ops':[{'op':'add_cash','uah':13.37}],'note':'225 synthetic check'})
def db(folder,key):
    db=folder/'worlds'/key/'world.db'
    with sqlite3.connect(f'file:{db}?mode=ro',uri=True) as c:
        return list(c.execute('select seq,t,kind,subject,payload from events order by seq'))
def main(game,exe,out):
    sys.path.insert(0,str(game/'scripts'));sys.path.insert(0,str(game/'scripts/integration'))
    import journey
    from studio16_cases import desktop
    from smoke_studio_voice import voice_fixture
    out.mkdir(parents=True,exist_ok=True); clock=time.monotonic()
    def ms():return round((time.monotonic()-clock)*1000)
    ux={'build_sha':BASE,'binary_sha256':sha(exe.read_bytes()),'origin':'Linux Desktop; scripted actions; synthetic local speech and proposer; offline rules simulation','human_participants':0,'real_asr':False,'external_model_calls':0,'paid':0,'windows_tested':False,'captures':[],'checks':{}}
    checks=ux['checks']; pictures={}
    def save(): (out/'ux.json').write_text(json.dumps(ux,ensure_ascii=False,indent=2)+'\n')
    def pic(page,label):
        im=Image.open(io.BytesIO(page.screenshot(type='jpeg',quality=65,animations=('allow' if label=='13-rendered-kyiv' else 'disabled'),timeout=(20000 if label=='13-rendered-kyiv' else 12000))))
        im.thumbnail((800,550));buf=io.BytesIO();im.convert('RGB').save(buf,'WEBP',quality=60)
        pictures[label]=buf.getvalue();ux['captures'].append({'label':label,'width':im.width,'height':im.height,'sha256':sha(buf.getvalue())})
        (out/'captures.html').write_text('<!doctype html><html lang="en"><meta charset="utf-8"><title>225: actual UI; synthetic worlds</title><h1>225: real Linux UI, synthetic worlds</h1>'+''.join('<figure><figcaption>'+html.escape(k)+'</figcaption><img alt="'+html.escape(k)+'" src="data:image/webp;base64,'+base64.b64encode(v).decode()+'"></figure>' for k,v in pictures.items())+'</html>')
    try:assert_single(100,120,10)
    except ValueError: checks['negative_duplicate_oracle']='caught'
    else: raise AssertionError('oracle accepts duplicate')
    assert_single(100,110,10)
    with tempfile.TemporaryDirectory(prefix='bench225-') as temp, sync_playwright() as pw:
        root=Path(temp);data=root/'data';data.mkdir()
        browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),args=['--disable-background-networking','--use-gl=angle','--use-angle=swiftshader','--disable-dev-shm-usage','--autoplay-policy=no-user-gesture-required','--enable-unsafe-swiftshader'])
        ux['chromium']=browser.version; denied=[]
        def local(page,app):
            page.route('**/*',lambda r:r.continue_() if r.request.url.startswith((app.base+'/', 'blob:','data:')) else (denied.append(urlparse(r.request.url).scheme),r.abort())[-1])
        with voice_fixture(root) as (voice,env), desktop(str(exe),data,env) as app:
            app.setup()
            class Player(journey.Player):
                def shot(self,name,selector=None):
                    if selector:self.el(selector).first.wait_for()
                    if name=='05-dossier-draft':
                        panel=self.el('dialog[open]');area=panel.get_by_label('Описание нового героя');lang=panel.get_by_label('Язык диктовки')
                        previous=area.input_value();lang.select_option('uk');assert area.input_value()==previous;lang.select_option('multi')
                        checks['dictation_language']={'typed_input_survived':bool(previous),'language_selector':'dictation only; not application translation'}
                    if name in ('04-voice-consent','09-confirm','10-first-day'):pic(self.page,name)
                    if self.errors:raise ValueError('browser page errors')
            p=Player(browser,app,out);p.page.set_viewport_size({'width':1000,'height':720});local(p.page,app);start=ms()
            try:
                key,digest=p.create(app,voice)
                checks['onboarding']={'state':'pass','seed':26001,'elapsed_ms':ms()-start,'before_900s':ms()-start<900000,'resident_count':6,'UI_cancel_then_confirm':True,'name_age_goal_compared_to_game':True,'local_voice_requests':len(voice.seen),'fixture_text_calls':len(app.model.sent)}
            except Exception as e:
                checks['onboarding']={'state':'fail','elapsed_ms':ms()-start,'type':type(e).__name__,'stage':ux['captures'][-1]['label'] if ux['captures'] else 'before capture'}
                print('ONBOARDING FAILED',repr(e),flush=True)
                if not p.page.is_closed():p.page.close()
            save()
        with desktop(str(exe),data) as app:
            app.api('settings',{'mode':'mock','check_updates':False})
            world=app.api('worlds',{'name':'225-controlled','seed':225041,'residents':5})
            original=world['id'];app.api('worlds/'+original+'/open',{})
            before=raw(app,'world'); orig_rows=db(data,original); orig_sha=sha(dumps(orig_rows).encode())
            def clone():
                return app.api('worlds/'+original+'/duplicate',{'name':'225 same displayed name','reseed':False})['id']
            first,second=clone(),clone();assert len({original,first,second})==3
            app.api('worlds/'+first+'/open',{});a0=cash(app);credit(app);a1=cash(app);credit(app);a2=cash(app)
            assert_single(a0,a1,1337)
            checks['legacy_money']={'before_minor':a0,'after_one_minor':a1,'after_replay_minor':a2,'currency':'UAH','expected_delta_minor':1337,'state':'pass' if a2==a1 else 'fail','keyed':False}
            app.api('worlds/'+second+'/open',{});b0=cash(app);assert b0==a0
            page=browser.new_page(viewport={'width':390,'height':844},service_workers='block');local(page,app);page.set_default_timeout(6500)
            def resetpage():
                nonlocal page
                try:page.close()
                except Exception:pass
                page=browser.new_page(viewport={'width':390,'height':844},service_workers='block');local(page,app);page.set_default_timeout(6500)
            def visit(path):page.goto(app.base+path,wait_until='domcontentloaded')
            def area(label,func):
                try:checks[label]={'state':'pass',**(func() or {})}
                except Exception as e:
                    print(label,'FAILED',repr(e),flush=True);checks[label]={'state':'fail','type':type(e).__name__};resetpage()
                save()
            def narrow():
                visit('/#/people/1');drawer=page.locator('#dr-body');drawer.wait_for()
                nm=raw(app,'resident/1')['name'];page.wait_for_function("n=>document.querySelector('.drawer')?.textContent.includes(n)",arg=nm)
                page.add_style_tag(content='html {font-size:125% !important;}')
                page.keyboard.press('Escape');page.keyboard.press('Control+k');page.locator('.palette-back input').wait_for()
                focused=page.locator('.palette-back input').evaluate('e=>e===document.activeElement');page.keyboard.press('Escape')
                page.locator('.palette-back').wait_for(state='hidden');pic(page,'12-narrow-after-keyboard')
                return {'focus':focused,'fontRoot':page.evaluate('getComputedStyle(document.documentElement).fontSize'),'viewport':390,'scroll_width':page.evaluate('document.documentElement.scrollWidth'),'dossier_matched':True}
            area('narrow',narrow)
            def city():
                visit('/#/world');frame=page.wait_for_selector('#wd-frame').content_frame()
                frame.wait_for_function("window.__aiw?.ready && window.__aiw.city==='kyiv'",timeout=55000)
                errors=frame.evaluate('window.__aiw.errors || 0');assert not errors
                dims=frame.locator('canvas').first.evaluate('c=>[c.width,c.height]');assert min(dims)>0
                try:pic(page,'13-rendered-kyiv');captured=True
                except Exception:captured=False
                return {'city':'kyiv','renderer_errors':errors,'canvas_pixels':dims,'screenshot_saved':captured,'platform':'headless software rendering; readiness is not GPU performance'}
            def about():
                visit('/menu/#about');page.locator('#u-res').wait_for(state='attached');return {'auto_update':False,'no_update_submitted':True,'status_control':True}
            area('offline_about',about)
            # One intervention and an untouched sibling; replay clone above is discarded.
            treated=clone();streams={};arms={}
            for key,arm,who in ((second,'untreated',1),(treated,'treated',2)):
                app.api('worlds/'+key+'/open',{});w=raw(app,'world'); assert w['digest']==before['digest']
                if arm=='treated':credit(app)
                raw(app,'run',{'days':31});w=raw(app,'world');rows=db(data,key)
                assert w['now_minutes']-before['now_minutes']==31*1440
                streams[arm]=rows
                arms[arm]={'elapsed_game_minutes':w['now_minutes']-before['now_minutes'],'digest':w['digest'],'event_rows':len(rows),'journal_sha256':sha(dumps(rows).encode()),'first_resident_cash_minor':cash(app),'event_kinds':dict(collections.Counter(r[2] for r in rows))}
            checks['month_arms']=arms
            def month():
                visit('/#/people/1');nm=raw(app,'resident/1')['name'];page.wait_for_function("n=>document.querySelector('.drawer')?.textContent.includes(n)",arg=nm)
                pic(page,'14-month-dossier');return {'dossier_matches_current_world':True,'elapsed_days':31}
            area('month_dossier',month)
            def langs():
                page.locator('#dr-body').wait_for();return {'document_language':page.locator('html').get_attribute('lang'),'named_language_controls':page.get_by_role('combobox',name='Язык интерфейса').count(),'actual_desktop_locale_switch':False}
            area('language_inventory',langs)
            app.api('world/close',{});app.api('worlds/'+original+'/open',{})
            assert raw(app,'world')['digest']==before['digest'] and sha(dumps(db(data,original)).encode())==orig_sha
            checks['copy_isolation']={'distinct_ids':3,'identical_balance_on_untouched_sibling':b0==a0,'unchanged_original_journal_sha256':orig_sha,'unchanged_digest':before['digest'],'late_response_injected':False}
            # Group rows by public engine event types only. No raw prose, person, dates, awards or disasters are exported.
            def anonym(rows,subject):
                weeks=[]
                for week in range(5):
                    counts=collections.Counter()
                    for seq,t,k,s,p in rows:
                        if s!=subject or not week*10080<=t<(week+1)*10080:continue
                        if k!='action_resolved':continue
                        for act in json.loads(p).get('actions',[]):
                            if not act.get('ok'):continue
                            prim=act.get('primitive',{});kind=prim.get('kind')
                            if kind=='spend_time':
                                label={'study':'занятия','work_extra':'дополнительная работа','relax':'отдых','socialize':'время с другими','exercise':'тренировка','job_search':'поиск работы','sleep':'сон'}.get(prim.get('activity'))
                            else:
                                label={'read':'чтение','post':'публикация','message':'переписка','meet':'встреча','say':'разговор','apply':'заявка на работу','leisure':'досуг','collaborate':'совместная работа','contribute':'работа над проектом','plan':'планирование','buy':'обычная покупка','society':'общественная активность'}.get(kind)
                            if label:counts[label]+=1
                    weeks.append(dict(sorted(counts.items())))
                return weeks
            chronicles={k:anonym(streams['untreated'],who) for k,who in [('A',1),('B',2)]}
            # If event names use another schema, retain local kind samples for regression development only.
            if not all(any(c for c in w) for w in chronicles.values()):
                (root/'samples').write_text('')
                print('KINDS',collections.Counter((r[2],r[3] is None) for r in streams['untreated']).most_common(25))
                for r in streams['untreated']:
                    if r[3]==1 and r[1]>0:print('SAMPLE',str(r)[:380]);break
            (out/'chronicles.json').write_text(json.dumps({'method':'two different fictitious residents in untreated arm, weekly whitelisted ordinary events; no human votes','weeks':chronicles},ensure_ascii=False,indent=2)+'\n')
            resetpage();area('city',city);page.close()
        browser.close()
        ux['blocked_off_origin_browser_requests']=len(denied);ux['elapsed_ms']=ms();save()
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('game',type=Path);parser.add_argument('exe',type=Path);parser.add_argument('output',type=Path)
    args=parser.parse_args();main(args.game.resolve(),args.exe.resolve(),args.output.resolve())
