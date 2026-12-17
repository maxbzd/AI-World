"""Real local Desktop R6. Only failure transport is intercepted. No fixture web server."""
from desktop import *
import argparse
from playwright.sync_api import sync_playwright, expect
from urllib.parse import urlsplit

def route(page, call, url, folder, width, seed, evidence, check3d):
    events=[]
    page.on('pageerror',lambda e:events.append(str(e)))
    world,db=create(call,folder,seed)
    # A newly created world has no firms. It still needs a way in and back.
    page.goto(url+'/#/business')
    cold=page.get_by_role('link',name='Карта мест')
    expect(cold).to_be_visible()
    cold.click()
    expect(page.locator('.empty')).to_be_visible()
    page.get_by_role('link',name='Вернуться к компаниям').click()
    expect(cold).to_be_visible()
    page.goto('about:blank')
    start,(owner,actor)=instrument(call,world,db)
    check=digest(db)
    page.goto(url+'/#/business')
    link=page.get_by_role('link',name='Карта мест')
    expect(link).to_be_visible()
    link.focus()
    link.press('Enter')
    page.locator('article').first.wait_for()
    assert page.url.startswith(url+'/maps.html?world='+world)
    expected=page.locator(f'article[data-business="{start}"]')
    def shot(name):
        page.screenshot(path=evidence/f'{width}-{name}.jpg',quality=80,full_page=width==390 and name in ["map","approved","warsaw"])
    def screen():
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        assert page.evaluate('''() => ["city","near"].every(id => {
          const el=document.getElementById(id), st=getComputedStyle(el);
          const ctx=document.createElement("canvas").getContext("2d"); ctx.font=st.font;
          const width=ctx.measureText(el.selectedOptions[0].text).width;
          return width+parseFloat(st.paddingLeft)+parseFloat(st.paddingRight)+18<=el.offsetWidth;
        })'''),page.locator('.controls').inner_text()
    screen(); shot('map')
    assert page.locator('#atlas path').count()==10
    page.locator('#q').fill('нет такого места')
    expect(page.locator('.empty')).to_be_visible()
    page.locator('#q').fill('Лист и кофе')
    assert page.locator('article').count()==2
    page.locator('#near').select_option('pecherskyi')
    assert page.locator('article').count()==1
    page.locator('#near').select_option('')
    page.locator('#q').fill('#'+str(start))
    assert page.locator('article').count()==1
    def begin(who,action):
        expected.get_by_text('Правка или отзыв').click()
        page.locator('#actor').select_option(str(who))
        page.locator('#action').select_option(action)
    def submit():
        page.get_by_role('button',name='Проверить',exact=True).click()
        page.get_by_role('button',name='Подтвердить',exact=True).click()
    def checkpoint():
        expect(page.locator('#message')).to_contain_text('записано',ignore_case=True)
        expect(expected).to_be_visible()
    begin(actor,'suggest')
    page.locator('#district').select_option('obolonskyi')
    page.keyboard.press('Escape')
    assert digest(db)==check and page.locator('#actor option').count()==0
    begin(actor,'suggest')
    page.locator('#district').select_option('obolonskyi')
    page.locator('#mode').select_option('all')
    shot('proposal')
    lost=[]
    def drop(route):
        if route.request.post_data_json['op']=='apply' and not lost:
            response=route.fetch()
            assert response.status==200
            lost.append(response.json()['revision'])
            route.abort()
        else: route.continue_()
    page.route('**/app/api/maps',drop)
    submit()
    retry=page.get_by_role('button',name='Повторить запрос')
    expect(retry).to_be_visible()
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    page.wait_for_timeout(150)
    retry.click()
    checkpoint()
    assert lost==[check[0]+1]
    page.unroute('**/app/api/maps',drop)
    assert 'Оболон' not in expected.inner_text()
    begin(owner,'accept:'+str(lost[0])); submit();checkpoint()
    expect(expected).to_contain_text('Оболон')
    expect(expected).to_contain_text('Открыто')
    begin(actor,'rate')
    page.get_by_role('button',name='Проверить',exact=True).click()
    expect(page.locator('#summary')).to_contain_text('Выберите оценку')
    page.locator('#stars').select_option('4');submit();checkpoint()
    expect(expected).to_contain_text('4.0 из 5')
    assert digest(db)[0]==check[0]+3
    page.locator('#open').check()
    page.locator('#near').select_option('pecherskyi')
    assert page.locator('article').count()==0
    page.locator('#near').select_option('obolonskyi')
    expect(expected).to_be_visible()
    screen();page.evaluate('window.scrollTo(0,0)');shot('approved')
    page.reload()
    expect(expected).to_contain_text('4.0 из 5')
    links=[]
    def fly(card,city,area):
        with page.expect_navigation():
            card.get_by_text('Район в 3D').click()
        assert 'city='+city+'&area='+area in page.url
        page.wait_for_function('d=>window.__aiw?.area===d && window.__aiw?.ready===true',arg=area,timeout=65000)
        assert page.evaluate('window.__aiw.errors')==[]
        expect(page.locator('#location b')).to_contain_text('район, не адрес')
        expect(page.locator('#location span')).to_have_text('Обзор без привязки к дому')
        assert page.evaluate('window.__aiw.city')==city
        page.wait_for_timeout(300)
        shot(city+'-3d')
        links.append(area)
        page.go_back()
        page.locator('article').first.wait_for()
    if check3d:fly(expected,'kyiv','obolonskyi')
    page.locator('#q').fill('');page.locator('#open').uncheck()
    page.locator('#city').select_option('warsaw')
    branch=page.locator(f'article[data-business="{start+2}"]')
    expect(branch).to_contain_text('Wola')
    assert page.locator('#atlas path').count()==13
    assert page.locator(f'article[data-business="{start+3}"]').get_by_text('Район в 3D').count()==0
    screen();shot('warsaw')
    if check3d:fly(branch,'warsaw','wola')
    # Old answer after switching worlds, then underlying active-world check must deny.
    second,other=create(call,folder,seed+900)
    call('/app/api/worlds/'+world+'/open',{})
    transitions=[]
    def late(rt):
        if rt.request.post_data_json['op']=='view' and not transitions:
            assert 'Загружаем' in page.locator('#message').inner_text()
            assert page.locator('article').count()==0
            old=rt.fetch()
            assert old.status==200
            transitions.append(call('/app/api/worlds/'+second+'/open',{})['id'])
            rt.fulfill(response=old)
        else:rt.continue_()
    page.route('**/app/api/maps',late)
    page.locator('#reload').click()
    expect(page.locator('#message')).to_contain_text('Мир')
    assert transitions==[second] and page.locator('article').count()==0
    page.unroute('**/app/api/maps',late)
    call('/app/api/worlds/'+world+'/open',{})
    page.locator('#reload').click()
    expect(branch).to_be_visible()
    assert digest(db)[0]==check[0]+3
    assert not events,events
    print(json.dumps(dict(seed=seed,width=width,actor=actor,owner=owner,business=start,
        before=check[0],after=digest(db)[0],lost_ack=lost[0],switched=True,districts=23,flight=links,
        errors=events)),flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('binary');ap.add_argument('output',type=Path)
    ap.add_argument('--clean',action='store_true');ap.add_argument('--flight',action='store_true')
    ap.add_argument('--widths',nargs='+',type=int,default=[390,768,1440])
    a=ap.parse_args();a.output.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory() as d,sync_playwright() as p:
        folder=Path(d)
        browser=p.chromium.launch(executable_path=os.environ['CHROMIUM'],args=['--enable-unsafe-swiftshader','--use-angle=swiftshader','--no-sandbox'])
        with desktop(a.binary,folder,True,os.environ.get('MAPS_HOME')) as (call,url,_):
            for i,width in enumerate(a.widths):
                context=browser.new_context(viewport=dict(width=width,height=900),reduced_motion='reduce')
                context.route('**/*',lambda rt:rt.continue_() if urlsplit(rt.request.url).hostname=='127.0.0.1' else rt.abort())
                page=context.new_page()
                page.set_default_timeout(15000)
                try:route(page,call,url,folder,width,a.clean*100+156001+i,a.output,a.flight and width==1440)
                except Exception:
                    page.screenshot(path=a.output/'error.jpg',quality=80)
                    print('Failure:',page.url,page.locator('body').inner_text()[:500],flush=True);raise
                finally:context.close()
        browser.close()
