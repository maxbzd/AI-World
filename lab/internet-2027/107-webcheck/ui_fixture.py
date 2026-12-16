"""Synthetic edge controls only. No evidence of a successful R6 publication."""
import os
from pathlib import Path
import tempfile
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import sync_playwright

from desktop import desktop


def check(host,browser,world,width):
    page=browser.new_page(viewport={'width':width,'height':860},locale='ru')
    page.set_default_timeout(4000)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    seen=[]
    def view(route):
        req=route.request
        fields=parse_qs(urlsplit(req.url).query)
        assert fields['world_id']==[world] and req.method=='GET'
        n=int(fields.get('version',['128'])[0])
        seen.append(n)
        title='Открытый показ · '+str(n)
        card=dict(world_id=world,site_id=15,page_id=16,owner_id=2,version=n,
            visibility='public',state='published',title=title,route='/show')
        frame=dict(world_id=world,minute=500,revision=650)
        if 'page_id' in fields:
            assert fields['page_id']==['16'] and fields['site_id']==['15']
            item=dict(**card,at_minute=n,author=1,source_seq=16+2*n,published_seq=17+2*n,
                content={'title':title,'blocks':[{'kind':'text','text':'З'*2000},
                  {'kind':'document','title':'Набросок','text':'<i>только текст</i>'},
                  {'kind':'contacts','resident_id':2}]})
            if n==121:
                item['visibility']='private'
            frame['data']=item
        else:
            frame['data']=[] if fields.get('after') else [card]
        route.fulfill(json=frame)
    page.route('**/api/builder?*',view)
    page.goto(host.origin+'/webcheck.html?world_id='+world)
    page.locator('.card').press('Enter')
    page.locator('article h1').wait_for()
    assert page.locator('aside a').count()==5 and not page.locator('article i').count()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.locator('aside a').last.press('Enter')
    page.locator('article h1').get_by_text('Открытый показ · 124',exact=True).wait_for()
    assert page.locator('aside a').count()==6
    page.locator('aside a').last.press('Enter')
    page.get_by_text('Мир или доступ изменились',exact=False).wait_for()
    assert not page.locator('article').count()
    assert 121 in seen and not errors
    page.close()
    print(width,'fixture only: 128 → 124 → unsupported private response rejected')


if __name__=='__main__':
    assert __debug__
    with tempfile.TemporaryDirectory() as tmp,desktop(Path(tmp),os.environ['BASE']) as host,sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM'))
        wid=host.create(107830)
        start=host.snapshot()
        for width in (390,768,1440):
            check(host,browser,wid,width)
        assert host.snapshot()==start
        browser.close()
