"""Offline desktop regression, two independent processes. See README for build."""
import argparse,json,os,sqlite3,sys,tempfile,urllib.request
from pathlib import Path
from decimal import Decimal
from urllib.parse import urlsplit
from oracle import delta,digest,encode,voice
from playwright.sync_api import sync_playwright,expect
def require(v,msg):
    if not v:raise AssertionError(msg)
def raw(app,path,body=None):
    data=None if body is None else json.dumps(body).encode()
    req=urllib.request.Request(app.base+path,data=data,headers={'X-AIWorld':'1','Content-Type':'application/json'})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=20) as resp:return json.load(resp)
def dossiers(app):return [raw(app,f'/api/resident/{i}') for i in range(1,7)]
def money(v):return int(Decimal(str(v))*100)
def run(game,exe,lang):
    sys.path.insert(0,str(game/'scripts'))
    from studio16_cases import desktop,SECOND
    from smoke_studio_voice import MIC
    name={'ru':'Вера Липова','uk':'Віра Липова'}[lang]
    msg={'ru':'Вера Липова. 50, нет, 15 лет. Архивистка звуков. Не хочу открывать фирму.','uk':'Віра Липова. 50, ні, 15 років. Архівістка звуків. Не хочу відкривати фірму.'}[lang]
    required=[name,'15',{'ru':'Не хочу открывать фирму','uk':'Не хочу відкривати фірму'}[lang]]
    # No microphone, no account, no access to any real provider or user saves.
    with tempfile.TemporaryDirectory(prefix='world214-') as tf:
        root=Path(tf)
        with desktop(str(exe),root) as app, sync_playwright() as pw:
            app.setup();w=app.world(214701);wid=app.world_id
            original=app.api(app.prefix+'prepare',{'offline':True})['people']
            app.model.kind='extra';app.model.extra={'name':name,'age':15}
            browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),args=['--disable-background-networking','--disable-dev-shm-usage','--autoplay-policy=no-user-gesture-required'])
            context=browser.new_context(service_workers='block',viewport={'width':1340,'height':900})
            context.add_init_script(MIC)
            captures=[];received=[msg];bad=msg.replace('15','50').replace(required[-1],'')
            def route(rt):
                url=urlsplit(rt.request.url)
                if url.netloc!=urlsplit(app.base).netloc:return rt.abort()
                if url.path.endswith('/dictation'):
                    buf=rt.request.post_data_buffer or b''
                    require(buf.startswith(b'\x1aE\xdf\xa3') and len(buf)>80,'no synthetic WebM')
                    captures.append({'language':lang,'type':'synthetic WebM tone','real_asr':False})
                    return rt.fulfill(json={'transcript':received[0]})
                if url.path.endswith('/prepare'):
                    resp=rt.fetch();body=resp.json()
                    # Deliberate test seam: exercise the *client* path without any key.
                    body['deepgram_ready']=True
                    return rt.fulfill(json=body)
                rt.continue_()
            context.route('**/*',route)
            page=context.new_page();page.set_default_timeout(12000);page.goto(app.ui)
            create=page.locator('[data-do=create]');create.click();panel=page.locator('dialog[open]')
            area=panel.get_by_label('Описание нового героя');tool=lambda k:panel.locator('[data-tool='+k+']')
            def dictate(text):
                received[0]=text;panel.get_by_label('Язык диктовки').select_option(lang)
                panel.locator('[data-voice=start]').click()
                expect(panel.locator('.studio-voice [role=status]')).to_contain_text('Идёт запись')
                page.wait_for_timeout(300);panel.locator('[data-voice=stop]').click();panel.locator('[data-voice=send]').click();expect(area).to_have_value(text)
            dictate(bad);damaged=voice(msg,area.input_value(),required,{'age':50},{'age':15},True);require(not damaged['pipeline_ok'],'damaged signal accidentally credited')
            area.fill('');dictate(msg);require(not app.model.sent,'mere transcription called author')
            tool('draft-model').click()
            panel.get_by_text('Черновик не изменён.',exact=False).wait_for();require(not tool('draft-add').count(),'invalid free profession for minor accepted')
            # Preserve the 15-year correction; reject incompatible salaried adult fixture.
            app.model.extra={'name':name,'age':15,'occupation':None,'profession':None,'wage':0}
            tool('draft-model').click();tool('draft-add').wait_for()
            snapshot=app.api(app.prefix+'prepare',{'offline':True})['people']
            require(snapshot==original,'preview wrote to world')
            tool('draft-discard').click();require(not tool('draft-add').count(),'discard kept card');tool('exit').click()
            require(app.api(app.prefix+'prepare',{'offline':True})['people']==original,'cancel wrote to world')
            create.click();area.fill('');msg=msg.replace('15','35');required[1]='35';app.model.extra={'name':name,'age':35,'profession':{'ru':'Архивистка звуков','uk':'Архівістка звуків'}[lang]};dictate(msg);tool('draft-model').click();tool('draft-add').click();expect(page.locator('sup')).to_have_text('6')
            require(app.model.sent[-1][1]['message']==msg,'transcript lost before proposer')
            require(page.locator('[data-k=name]').input_value()==name,'wrong preview resident')
            page.locator('[data-do=start]').click();page.locator('#st-decision [data-answer=yes]').click()
            page.wait_for_url(lambda url:url.split('#')[0]==app.base+'/')
            before=dossiers(app);target=before[-1];require(target['name']==name and target['age']==35,'wrong creation')
            # Move to duplicate only. Retain original for cross-world check.
            copyid=app.api('worlds/'+wid+'/duplicate',{'name':'214 local comparison','reseed':False})['id']
            app.api('worlds/'+copyid+'/open',{});require(dossiers(app)==before,'duplicate changed dossier')
            def god(ops,note): return raw(app,'/api/god',{'targets':[6],'ops':ops,'note':note})
            # Exact slot in profile; unrelated residents must remain byte equivalent.
            current=target['work']['profession'];new='teacher' if current!='teacher' else 'doctor'
            god([{'op':'set_job','profession':new,'wage_uah':12000}], '214 job')
            after=dossiers(app);require(before[:-1]==after[:-1],'changed other dossier')
            diff=delta(before[-1],after[-1])
            expected_diff={'work.profession','work.wage_uah','work.profession_title','work.occupation','timeline','diary','life.god_touches','facts'}
            require(set(diff)==expected_diff and after[-1]['work']['wage_uah']==12000 and after[-1]['work']['occupation'] is None,'unexpected fields in profession diff')
            require(after[-1]['work']['profession']==new and after[-1]['name']==name and after[-1]['age']==35,'targeted edit incorrect')
            protected={k:target[k]==after[-1][k] for k in ('id','name','age','portrait','traits','body')}
            require(all(protected.values()),'immutable field changed')
            body=[{'op':'add_cash','uah':13.37}]
            prior=raw(app,'/api/world')['residents'];old=money(next(z['cash_uah'] for z in prior if z['id']==6))
            god(body,'214 repeat');app.api('world/close',{});app.api('worlds/'+copyid+'/open',{});god(body,'214 repeat')
            totals=raw(app,'/api/world')['residents'];now=money(next(z['cash_uah'] for z in totals if z['id']==6))
            # Independent journal inspection below, the oracle is 1337 rather than 2674.
            db=root/'worlds'/copyid/'world.db'
            with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as con:
                cols=[a[1] for a in con.execute('pragma table_info(events)')]
                require(bool(cols),'missing journal');events=[dict(zip(cols,row)) for row in con.execute('SELECT * FROM events')]
                count=sum('214 repeat' in str(e) for e in events)
            require(count>0,'missing repeat evidence')
            require([(r['id'],r['cash_uah']) for r in prior if r['id']!=6]==[(r['id'],r['cash_uah']) for r in totals if r['id']!=6],'credited bystander')
            app.api('worlds/'+wid+'/open',{});require(dossiers(app)==before,'other save changed')
            browser.close()
        with desktop(str(exe),root) as restarted:
            restarted.api('worlds/'+copyid+'/open',{});persist=dossiers(restarted)
            require(persist[-1]['work']['profession']==new and persist[:-1]==before[:-1],'reopen drift')
            restarted.api('settings',{'mode':'mock','check_updates':False})
            horizon={}
            # Distinct branches for each intervention: do not conflate job and funds.
            for arm in ('control','job','cash_repeat'):
                cid=restarted.api('worlds/'+wid+'/duplicate',{'name':'214 '+arm,'reseed':False})['id']
                restarted.api('worlds/'+cid+'/open',{})
                def apply(ops,note):return raw(restarted,'/api/god',{'targets':[6],'ops':ops,'note':note})
                if arm=='job':apply([{'op':'set_job','profession':new,'wage_uah':12000}],'214 job')
                if arm=='cash_repeat':
                    for _ in range(2):apply(body,'214 repeat')
                begin=dossiers(restarted)[-1]
                raw(restarted,'/api/run',{'days':31});end=dossiers(restarted)[-1]
                require(begin['today']!=end['today'],'clock did not advance')
                def summary(r):
                    fin=r['finances'] if 'finances' in r else r['wealth'] if 'wealth' in r else r['finance']
                    return {'day':r['today'],'profession':r['work']['profession'],'cash_minor':money(fin['cash_uah']),'wages_earned_minor':money(fin['earned_wages_uah']),'occupation':r['work']['occupation'],'diary_entries':len(r['diary'])}
                horizon[arm]={'at_edit':summary(begin),'after_31_days':summary(end)}
            restarted.api('worlds/'+wid+'/open',{});require(dossiers(restarted)==before,'horizon mutated source')
        return {'language':lang,'clock':horizon,'scope':'Linux Desktop real + Chromium; mock ASR and fixture author, not linguistic understanding','voice_ingress':captures,'bad_transcript':damaged,
         'clean_slot_check':voice(msg,msg,required,{'age':target['age']},{'age':35},before[:-1]==after[:-1]),'unchanged_until_preview_and_cancel':True,'minor_age_15_incompatible_job_rejected':True,'minor_no_job_preview_cancelled':True,'created':{'name':name,'age':35,'profession':target['work']['profession'],'wage':target['work'].get('wage_uah'),'note':'prewritten local fixture; negation and full-semantic gloss not independently rated'},
         'target_id':6,'bystander_count':5,'bystanders_unchanged_after_edit_and_restart':True,'original_save_unchanged':True,'edit_expected':{'work.profession':new,'work.wage_uah':12000},'field_diff':diff,'protected_fields':protected,'money':{'expected_kopeks':1337,'actual_kopeks':now-old,'events':count,'pass':now-old==1337 and count==1},'persisted':True}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('game',type=Path);p.add_argument('exe',type=Path);p.add_argument('out',type=Path);a=p.parse_args()
    out=[run(a.game.resolve(),a.exe.resolve(),l) for l in ('ru','uk')];a.out.write_text('\n'.join(encode(x) for x in out)+'\n');print('local desktop completes:',[(x['language'],x['money']) for x in out])

