"""Local Chromium under Playwright; no network backend. Requires Chromium and Pillow."""
import argparse,copy,io,json,os
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from PIL import Image
HERE=Path(__file__).resolve().parent
def test(out):
    base=json.loads((HERE/'sample.json').read_text())
    def upload(page,obj):
        s=obj if isinstance(obj,str) else json.dumps(obj,ensure_ascii=False)
        page.locator('#file').set_input_files({'name':'public.json','mimeType':'application/json','buffer':s.encode()})
        expect(page.locator("#file")).to_have_value("")
    out.mkdir(parents=True,exist_ok=True)
    def snap(page,name):
        im=Image.open(io.BytesIO(page.screenshot()))
        im.convert('RGB').save(out/name,'WEBP',quality=75,method=6)
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.getenv('CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox','--disable-background-networking','--disable-gpu','--disable-dev-shm-usage','--no-zygote','--single-process'])
        session=b.new_context(offline=True,locale='ru-RU')
        hold=session.new_page();req=[];errors=[]
        for width,height in [(360,800),(768,900),(1440,900)]:
            p=session.new_page();p.set_viewport_size({'width':width,'height':height});p.on('pageerror',lambda e:errors.append(str(e)));p.on('request',lambda r:req.append(r.url))
            p.goto((HERE/'index.html').as_uri())
            def v():return p.locator('#view')
            def numbers():return p.locator('.metric strong').all_text_contents()
            def nooverflow():assert p.evaluate('document.documentElement.scrollWidth <= innerWidth')
            assert numbers()==['2','1','1','1 / 2'];assert '50.0%' in v().inner_text()
            p.keyboard.press('Tab');assert p.locator('#lang').evaluate("e=>e===document.activeElement")
            p.keyboard.press('Enter');assert p.locator('html').get_attribute('lang')=='uk'
            p.locator('#tab-atlas').focus();p.keyboard.press('Enter');assert v().locator('details').count()==120
            nooverflow();p.locator('#q').fill('обізнаності');assert v().locator('details').count()==1
            s=v().locator('summary');s.focus();p.keyboard.press('Enter');assert v().locator('details[open]').count()==1
            p.locator('#st').select_option('pass');assert v().locator('details').count()==0;p.locator('#q').fill('');p.locator('#st').select_option('');nooverflow()
            if width==360:snap(p,'360-atlas-uk.webp')
            p.locator('#tab-stories').click();assert v().locator('details').count()==8
            p.locator('#tab-pair').click();assert v().locator('.panel').count()==2
            v().locator('summary').nth(1).click();v().locator('details[open] pre').wait_for();assert 'action_resolved' in v().inner_text() and '16130053312188073565' in v().inner_text();nooverflow()
            if width==768:snap(p,'768-pair-uk.webp')
            p.locator('#tab-stats').click();assert '16.67 [-38.38, 71.71]' in v().inner_text();nooverflow()
            p.locator('#lang').click();p.locator('#tab-journal').click()
            if width==1440:snap(p,'1440-journal-ru.webp')
            bad=copy.deepcopy(base);bad['tables']['attempts'][0]['output']=None
            upload(p,bad);assert 'Отклонено' in p.locator('#feedback').inner_text() and numbers()==['2','1','1','1 / 2']
            empty=copy.deepcopy(base)
            for k in empty['tables']:empty['tables'][k]=[]
            upload(p,empty);assert numbers()==['0','0','0','0 / 0'] and 'Нет запланированных' in v().inner_text()
            custom=copy.deepcopy(base);obs='<i class="literal">текст</i>'+'ж'*1100
            custom['tables']['public'][0]['observation']=obs
            orig=custom['tables']['attempts'][0]
            reserve={**orig,'attempt_id':'next','fallback_for':'a1','cost':{'minor':245,'currency':'UAH'}}
            orig.update(status='invalid',output=None,raw_output='invalid JSON',cost={'minor':3,'currency':'USD'})
            custom['tables']['attempts'].append(reserve);custom['tables']['scores']=[]
            upload(p,custom);assert numbers()==['2','1','1','0 / 2']
            assert '100.0%' in v().inner_text() and 'USD 3' in v().inner_text() and 'UAH 245' in v().inner_text()
            v().locator('summary').first.click();v().locator('details[open] pre').first.wait_for();assert obs in v().inner_text() and v().locator('i.literal').count()==0
            assert 'next' in v().inner_text() and 'invalid JSON' in v().inner_text();nooverflow()
            upload(p,'{"format":');assert 'Отклонено' in p.locator('#feedback').inner_text() and numbers()==['2','1','1','0 / 2']
            p.locator('#reset').click();assert numbers()==['2','1','1','1 / 2'];p.close()
        assert errors==[],errors
        assert not [u for u in req if not u.startswith('file:')],req
        print('3/3 offline browser suites; no HTTP requests; Chromium', b.version);b.close()
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--out',type=Path,required=True);test(ap.parse_args().out)
