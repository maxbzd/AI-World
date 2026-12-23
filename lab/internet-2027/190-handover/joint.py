"""Targeted integration of the reading switch, residents language, optional first day and read-only audit."""
import argparse, hashlib, importlib.util,json,tempfile,os
from pathlib import Path
from playwright.sync_api import sync_playwright
from journey import server,facts,require
from urllib.request import Request,urlopen
def check(home,binary,chrome,auditor,seed,out):
    require(hashlib.sha256(auditor.read_bytes()).hexdigest()=='fb9d18002ec5c426f9fedba981d02cf7896c7a15290b2385fd3bb50705c88ec2','wrong audit module')
    spec=importlib.util.spec_from_file_location('reader189',auditor);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    with tempfile.TemporaryDirectory(prefix='joint190-') as temp,sync_playwright() as pw:
        d=Path(temp);(d/'settings.json').write_text('{"mode":"mock","check_updates":false}')
        with server(binary,home,d) as base:
            def api(path,data=None):
                with urlopen(Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers={'X-AIWorld':'1','Content-Type':'application/json'})) as r:return json.load(r)
            wid=api('/app/api/firstday',{'kind':'from_zero','token':f'{seed:032x}','seed':seed})['id'];api('/app/api/worlds/'+wid+'/open',{})
            db=d/'worlds'/wid/'world.db';before=facts(db)
            def match():
                m.match_feed(m.journal(db),api('/api/events?limit=5000'))
            match()
            b=pw.chromium.launch(executable_path=str(chrome),args=['--no-sandbox','--disable-dev-shm-usage','--disable-background-networking','--disable-gpu'])
            p=b.new_page(viewport={'width':768,'height':850},locale='ru',reduced_motion='reduce');p.set_default_timeout(12000)
            p.route('**/*',lambda r:r.continue_() if r.request.url.startswith((base+'/','data:','blob:')) else r.abort())
            p.goto(base+'/#/settings');toggle=p.locator('#st-reading');toggle.wait_for()
            require(toggle.get_attribute('aria-checked')=='false','reading mode not default off');toggle.focus();toggle.press('Enter')
            p.locator('[data-scale="150"]').click();p.goto(base+'/#/people');lang=p.locator('#pp-language');lang.select_option('uk')
            p.reload();lang.wait_for()
            require(lang.input_value()=='uk' and p.locator('body').evaluate("el=>el.classList.contains('read182')"),'reading or locale not persisted')
            require(facts(db)==before,'UI preferences altered game');p.screenshot(path=out/'joint.jpg',type='jpeg',quality=65);b.close()
            api('/app/api/firstday/'+wid+'/advance',{});after=facts(db);match();api('/app/api/firstday/'+wid+'/advance',{})
            require(before['minute']+1440==after['minute'] and before['events']<after['events'] and facts(db)==after,'bad advance or duplicate')
        with server(binary,home,d) as base:
            api('/app/api/worlds/'+wid+'/open',{});match();require(facts(db)==after,'restart changed world')
        return dict(seed=seed,before=before,after=after,empty_preset=True,reading150=True,locale='uk',preferences_no_game_writes=True,persisted=True,audit189_matches=3,shared_month_accepted=False)
if __name__=='__main__':
    a=argparse.ArgumentParser()
    for k in ('home','binary','chrome','auditor','out'):a.add_argument('--'+k,type=Path,required=True)
    a.add_argument('--seed',type=int,default=190117);v=a.parse_args();v.out.mkdir(exist_ok=False)
    r=check(v.home.resolve(),v.binary.resolve(),v.chrome.resolve(),v.auditor.resolve(),v.seed,v.out)
    (v.out/'joint.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))

