"""Explicit JS component probes, not actual R6 acceptance or screenshots.
A local in-memory synthetic HTTP surface injects stale/denied rights and long fields.
"""
from pathlib import Path
import json
import os
from playwright.sync_api import sync_playwright,expect


def test(width):
    active='A'
    doc={'target':{'world_id':'A','kind':'post','app_id':8,'version':1,'id':70},
         'published_minute':100, 'expires_minute':None, 'author':3,
         'name':'Марта ' + ('И'*240), 'title':'Спільнота',
         'text':'Виставка. <img src="non-route" onerror="bad()"> '+('т'*420),
         'source_seq':97,'visibility':'public','public_context':True,'listed':True,'status':'live'}
    revision=100
    top=Path('viewer').resolve()
    seen=[]
    def handler(route):
        url=route.request.url
        assert url.startswith('http://localhost:11809/')
        path=url.split('11809/')[-1]
        seen.append(path)
        if not path:
            return route.fulfill(body='<div id="view"><div id="test"></div></div>', content_type='text/html')
        if path.startswith('app/'):
            file=(top/path).resolve()
            assert file.is_relative_to(top) and file.is_file()
            return route.fulfill(path=file)
        assert path in ['api/search','api/search/scope']
        if active!='A':
            return route.fulfill(status=409,body='changed')
        data={'world_id':active,'revision':revision}
        if path=='api/search':
            data.update(now_minute=101,documents=[doc])
        route.fulfill(body=json.dumps(data),content_type='application/json')
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM'),headless=True)
        p=b.new_page(viewport={'width':width,'height':800})
        p.set_default_timeout(5000)
        p.route('**/*',handler)
        p.goto('http://localhost:11809/')
        for style in ['tokens','base','components','layout','pages']:
            p.add_style_tag(url='/app/css/'+style+'.css')
        p.evaluate("""async()=>{
          const {R}=await import('/app/core/store.js');
          const {route}=await import('/app/core/router.js');
          const page=await import('/app/search/page.js');
          route.page='search';
          R.world.set({world_id:'A',search109:true});
          window.instance=page.default(document.querySelector('#test'));
        }""")
        status=p.locator('[data-label]')
        expect(status).to_contain_text('Что ищем')
        field=p.locator('#s109-q')
        field.fill('виставка')
        field.press('Enter')
        first=p.locator('[data-open]').first
        first.wait_for()
        assert not p.locator('img').count()
        assert 'non-route' not in seen
        assert p.locator('.s109').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
        first.press('Enter')
        p.locator('[data-back]').wait_for()
        assert p.locator('article p').text_content()==doc['text'] and not p.locator('img').count()
        assert p.locator('.s109').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
        p.locator('[data-back]').press('Enter')
        first.wait_for()
        doc['target']['version']+=1
        revision+=1
        doc['source_seq']+=1
        first.press('Enter')
        expect(status).to_contain_text('недоступна')
        assert not p.locator('article').count()
        field.press('Enter')
        first.wait_for()
        doc['visibility']='private'
        first.press('Enter')
        expect(status).to_contain_text('недоступна')
        assert 'Виставка.' not in p.locator('body').inner_text()
        assert 'Спільнота' not in p.locator('body').text_content()
        doc['visibility']='public'
        field.press('Enter')
        first.wait_for()
        field.fill('другой запрос')
        active='B'
        expect(p.locator('select[name=topic] option')).to_have_count(1,timeout=4500)
        assert not p.locator('article').count()
        p.evaluate('instance.destroy()')
        b.close()
        print(json.dumps(dict(width=width,control='synthetic',denied=True,stale=True,editing_world_switch=True)))


if __name__=='__main__':
    for size in [390,768,1440]:
        test(size)
