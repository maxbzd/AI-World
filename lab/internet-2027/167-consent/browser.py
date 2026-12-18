"""Real headless Chromium; synthetic local owner and an unrelated anonymous context."""
import argparse, pathlib, tempfile
from playwright.sync_api import sync_playwright, expect
from campaign import cli,host

def run(a):
    out=a.out.resolve();out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='r6-consent-ui-') as t, sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=str(a.chromium.resolve()),args=['--no-sandbox'])
        try:
            for width in (390,768,1440):
                db=pathlib.Path(t)/f'{width}.db';cli(a.stock.resolve(),'new','--db',db,'--seed',167000+width,'--residents',16)
                with host(a.server.resolve(),db,static='viewer') as c:
                    author=b.new_context(viewport={'width':width,'height':900});reader=b.new_context(viewport={'width':width,'height':900})
                    ap=author.new_page();rp=reader.new_page()
                    try:
                        ap.goto(c.base+'/#/social');ap.get_by_role('link',name='Права публикаций',exact=True).click(timeout=10000);ap.locator('summary').click();ap.locator('#token').fill(c.token);ap.locator('#auth').click()
                        ap.wait_for_function("document.querySelector('#status').textContent.includes('доступно: 0')")
                        val='Вымышленный городской сад '+str(width);ap.locator('#draft').fill(val);ap.select_option('#aud','public');ap.check('#reuse');ap.locator('#publish').click()
                        expect(ap.locator('#text')).to_have_text(val,timeout=8000);ap.locator('#draft').fill('');link=ap.url
                        rp.goto(link);expect(rp.locator('#text')).to_have_text(val)
                        rp.select_option('#surface','collection');rp.locator('#save').click()
                        assert val not in rp.evaluate("JSON.stringify(localStorage)")
                        assert rp.evaluate("document.documentElement.scrollWidth<=innerWidth")
                        rp.locator('#save').focus();rp.keyboard.press('Tab');assert rp.locator('#restore').evaluate("el=>el===document.activeElement")
                        rp.screenshot(path=str(out/f'{width}-granted.png'),full_page=True)
                        ap.select_option('#aud','private');ap.uncheck('#reuse');ap.locator('#edit').click();expect(ap.locator('#status')).to_contain_text('версия 2',timeout=6000)
                        rp.locator('#restore').click();expect(rp.locator('#text')).to_have_text('Недоступно')
                        assert val not in rp.locator('body').inner_text()
                        rp.screenshot(path=str(out/f'{width}-revoked.png'),full_page=True)
                        rp.goto(c.base+'/consent');rp.go_back();expect(rp.locator('#text')).to_have_text('Недоступно')
                        rp.reload();expect(rp.locator('#text')).to_have_text('Недоступно')
                        ap.locator('#inspect').click();expect(ap.locator('#preview')).to_contain_text('Публикаций: 1')
                        expect(ap.locator('#close')).to_be_enabled();ap.locator('#close').click();expect(ap.locator('#status')).to_contain_text('версия 3')
                        print(f'{width}: granted / saved pointer / revoked / history / reload / keyboard / preview / closure passed',flush=True)
                    finally:author.close();reader.close()
        finally:b.close()
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for x in ['stock','server','chromium','out']:p.add_argument('--'+x,type=pathlib.Path,required=True)
    run(p.parse_args())
