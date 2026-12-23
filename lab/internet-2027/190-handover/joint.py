"""Targeted integration of the reading switch, residents language, optional first day and read-only audit."""
import argparse, hashlib, importlib.util,json,tempfile,os
from pathlib import Path
from playwright.sync_api import sync_playwright, TimeoutError as BrowserTimeout, Error as BrowserError, expect
from journey import server,facts,require
from urllib.request import Request,urlopen
def settings(p):
    p.locator('#play-open').click()
    p.locator('#nav [data-nav="settings"]').click()
    toggle=p.locator('#st-reading');toggle.wait_for()
    return toggle

def computed_scale(p):
    return p.locator('body').evaluate("""el=>el.classList.contains('read182') ?
        Number(getComputedStyle(el).getPropertyValue('--read-scale').trim()) : null""")

def select_scale(p,n):
    toggle=settings(p)
    if toggle.get_attribute('aria-checked')=='false':
        toggle.focus();toggle.press('Enter')
    p.locator('[data-scale="'+str(n)+'"]').click()
    require(computed_scale(p)==n/100,'computed scale mismatch')
    expect(p.locator('[data-scale="'+str(n)+'"]')).to_have_attribute('aria-pressed','true')

def tab(p,name):
    p.locator('#play-tabs [data-page="'+name+'"]').click()

def page_at(b,base):
    p=b.new_page(viewport={'width':768,'height':850},locale='ru',reduced_motion='reduce')
    p.set_default_timeout(12000)
    p.route('**/*',lambda r:r.continue_() if r.request.url.startswith((base+'/','data:','blob:')) else r.abort())
    p.goto(base+'/')
    return p

def reading_text(p, section, selector):
    tab(p,section)
    element=p.locator(selector).first
    element.wait_for(timeout=3000)
    return element

def rendered(p,selector):
    element=p.locator(selector).first
    element.wait_for()
    p.locator('.rd-discreet').wait_for(state='hidden')
    require(p.locator('.rd-warning').count()==0,'reading history incomplete')
    # Viewer rebuilds the list as history is loaded; resolve the locator again
    # rather than using a detached handle from an earlier render. Only retry
    # that specific race; all other browser failures must fail the trial.
    for _ in range(4):
        try:
            element.evaluate("el=>el.scrollIntoView({block:'center',behavior:'instant'})")
            expect(element).to_be_visible()
            expect(element).to_be_in_viewport(ratio=0.05)
            return element.evaluate("""el=>({font:parseFloat(getComputedStyle(el).fontSize),text:el.innerText})""")
        except BrowserError as e:
            if 'not attached' not in str(e):raise
    raise RuntimeError('reading text did not remain attached')

def inspect_reading(p,api,db,out):
    # A from_zero world can honestly have neither publications nor messages
    # on the first day. Extend only this disposable, already audited copy.
    # Bound the additional time; never inject posts or a substitute DOM node.
    for target in (1,14,60):
        elapsed=facts(db)['minute']//1440
        if target>elapsed:
            api('/api/run',{'days':target-elapsed})
        page_state=facts(db)
        found=None
        for section,selector in (('chats','.rd .bub'),('social','.rd .sx-text')):
            try:
                element=reading_text(p,section,selector)
            except BrowserTimeout:
                continue
            found=(section,selector)
            break
        if found:break
    require(found is not None,'no native readable text by day 60')
    section,selector=found
    select_scale(p,100)
    element=reading_text(p,section,selector);p.reload()
    baseline=rendered(p,selector)
    require(computed_scale(p)==1.0 and baseline['text'].strip(),'missing 100% control')
    p.screenshot(path=out/'reading-100.jpg',type='jpeg',quality=65)
    select_scale(p,150)
    element=reading_text(p,section,selector);p.reload()
    enlarged=rendered(p,selector)
    require(computed_scale(p)==1.5,'150% lost after page reload')
    require(enlarged['text']==baseline['text'],'different reading sample')
    require(abs(enlarged['font']-baseline['font']*1.5)<0.1,'rendered font not enlarged')
    p.screenshot(path=out/'reading-150.jpg',type='jpeg',quality=65)
    require(facts(db)==page_state,'reading text altered game journal')
    return dict(days=target,section=section,font100_px=baseline['font'],font150_px=enlarged['font'],
                text_sha256=hashlib.sha256(enlarged['text'].encode()).hexdigest(),journal=page_state,
                persisted_scale=computed_scale(p))

def check(home,binary,chrome,auditor,seed,out):
    require(hashlib.sha256(auditor.read_bytes()).hexdigest()=='fb9d18002ec5c426f9fedba981d02cf7896c7a15290b2385fd3bb50705c88ec2','wrong audit module')
    spec=importlib.util.spec_from_file_location('reader189',auditor);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    with tempfile.TemporaryDirectory(prefix='joint190-') as temp,sync_playwright() as pw:
        d=Path(temp);(d/'settings.json').write_text('{"mode":"mock","check_updates":false}')
        with server(binary,home,d) as base:
            def api(path,data=None):
                with urlopen(Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers={'X-AIWorld':'1','Content-Type':'application/json'}),timeout=120) as r:return json.load(r)
            wid=api('/app/api/firstday',{'kind':'from_zero','token':f'{seed:032x}','seed':seed})['id'];api('/app/api/worlds/'+wid+'/open',{})
            db=d/'worlds'/wid/'world.db';before=facts(db)
            def match():
                m.match_feed(m.journal(db),api('/api/events?limit=5000'))
            match()
            b=pw.chromium.launch(executable_path=str(chrome),args=['--no-sandbox','--disable-dev-shm-usage','--disable-background-networking','--disable-gpu'])
            p=page_at(b,base);toggle=settings(p)
            require(toggle.get_attribute('aria-checked')=='false' and computed_scale(p) is None,'reading mode not default off')
            toggle.focus();toggle.press('Enter')
            # Negative control: actually select another size and reload.
            p.locator('[data-scale="125"]').click();p.reload()
            expect(p.locator('[data-scale="125"]')).to_have_attribute('aria-pressed','true')
            scale_control=computed_scale(p)
            require(scale_control==1.25,'125% control lost after reload')
            p.locator('[data-scale="150"]').click();p.reload()
            expect(p.locator('[data-scale="150"]')).to_have_attribute('aria-pressed','true')
            require(computed_scale(p)==1.5,'150% control lost after reload')
            p.screenshot(path=out/'settings-150.jpg',type='jpeg',quality=65)
            tab(p,'people');lang=p.locator('#pp-language');lang.select_option('uk')
            p.reload();lang.wait_for()
            scale_persisted=computed_scale(p)
            require(lang.input_value()=='uk' and scale_persisted==1.5,'reading or locale not persisted')
            require(facts(db)==before,'UI preferences altered game');p.screenshot(path=out/'joint.jpg',type='jpeg',quality=65);b.close()
            api('/app/api/firstday/'+wid+'/advance',{});after=facts(db);match();api('/app/api/firstday/'+wid+'/advance',{})
            require(before['minute']+1440==after['minute'] and before['events']<after['events'] and facts(db)==after,'bad advance or duplicate')
        with server(binary,home,d) as base:
            api('/app/api/worlds/'+wid+'/open',{});match();require(facts(db)==after,'restart changed world')
            b=pw.chromium.launch(executable_path=str(chrome),args=['--no-sandbox','--disable-dev-shm-usage','--disable-background-networking','--disable-gpu'])
            p=page_at(b,base)
            visible=inspect_reading(p,api,db,out)
            b.close()
        return dict(seed=seed,before=before,after=after,empty_preset=True,reading150=scale_persisted==1.5,
                    scale_control=scale_control,scale_persisted=scale_persisted,rendered_text=visible,
                    locale='uk',preferences_no_game_writes=True,persisted=True,audit189_matches=3,shared_month_accepted=False)
if __name__=='__main__':
    a=argparse.ArgumentParser()
    for k in ('home','binary','chrome','auditor','out'):a.add_argument('--'+k,type=Path,required=True)
    a.add_argument('--seed',type=int,default=190117);v=a.parse_args();v.out.mkdir(exist_ok=False)
    r=check(v.home.resolve(),v.binary.resolve(),v.chrome.resolve(),v.auditor.resolve(),v.seed,v.out)
    (v.out/'joint.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))

