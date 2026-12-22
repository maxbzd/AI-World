"""Real R6 HTTP + Playwright. No mocked truth and no existing user profile."""
import argparse, os, sys, json, pathlib
from playwright.sync_api import expect, sync_playwright
here=pathlib.Path(__file__).resolve()
sys.path.insert(0,str(here.parents[2]/'fork_lab'))
from desktop import desktop
p=argparse.ArgumentParser();p.add_argument('desktop');p.add_argument('output');args=p.parse_args()
out=pathlib.Path(args.output);out.mkdir(parents=True,exist_ok=True);checks=[]
with desktop(args.desktop) as app,sync_playwright() as pw:
    app.call('/app/api/settings',{'check_updates':False})
    browser=pw.chromium.launch(executable_path=os.getenv('PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH'))
    for width in (390,768,1440):
        world=app.call('/app/api/worlds',{'name':'Лабораторный мир','residents':14,'seed':177000+width,'open':False})['id']
        before=app.fingerprint(world);page=browser.new_page(viewport={'width':width,'height':900},device_scale_factor=1)
        errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        page.route('**/*',lambda route: route.continue_() if route.request.url.startswith(app.url+'/') else route.abort())
        page.goto(app.url+'/menu/#worlds');slot=page.locator('[data-id="'+world+'"]')
        slot.locator('details summary').click();slot.locator('[data-a=digital-fork]').focus();page.keyboard.press('Enter')
        expect(page.locator('#out')).to_contain_text('Выберите правила')
        expect(page.locator('#next')).to_be_hidden();expect(page.locator('#apply')).to_be_disabled()
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.locator('#preview').focus();page.keyboard.press('Enter');expect(page.locator('#out')).to_contain_text('Предпросмотр')
        page.locator('[name=days]').fill('31');expect(page.locator('#apply')).to_be_disabled()
        page.locator('[name=days]').fill('30');page.locator('#preview').click();expect(page.locator('#apply')).to_be_enabled()
        page.screenshot(path=out/f'preview-{width}.jpg',type='jpeg',quality=70,full_page=True)
        page.locator('#apply').focus();page.keyboard.press('Enter');expect(page.locator('#out')).to_contain_text('Развилка готова')
        listing=app.call('/app/api/worlds')['worlds'];children=[x for x in listing if x.get('parent')==world];assert len(children)==1
        child=children[0]['id'];assert app.db(child).exists() and app.fingerprint(world)==before
        page.screenshot(path=out/f'created-{width}.jpg',type='jpeg',quality=70,full_page=True)
        if width==768: page.locator('#back').click();target=world
        else: page.locator('#play').click();target=child
        page.wait_for_url(app.url+'/');opened=app.call('/app/api/worlds');assert opened['current']==target,(opened['current'],target)
        assert not errors,errors
        checks.append({'width':width,'browser':browser.version,'actual_open':'source' if target==world else 'fork','source_unchanged':True})
        page.close()
    page=browser.new_page();page.goto(app.url+'/menu/digital-fork.html');expect(page.locator('#out')).to_contain_text('Сначала выберите');expect(page.locator('#apply')).to_be_disabled();page.close();browser.close()
(out/'browser.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2)+'\n')
