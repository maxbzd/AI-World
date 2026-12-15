"""Deterministic UI harness. Stub camera, not evidence of rendering or real visits."""
import sys

from compare import browser_for, desktop, sync_playwright

MAIN = """
import { openDay } from './follow-day.js';
const idx = await fetch('./data/kyiv2019/index.json').then(r=>r.json());
const host = window.frameElement;
const api = { ready:true, errors:[] };
window.flights = [];
const b = document.createElement('button');
b.id='test-open';
document.querySelector('#dock').append(b);
b.onclick = () => openDay({host,idx,city:'kyiv',api,turn(){},fly(x,z,r){
  window.flights.push({x,z,r}); Object.assign(api,{x,z,r});
}});
window.testOpen = () => b.click();
"""


def run(exe):
    with desktop(exe) as (base, call), sync_playwright() as p, browser_for(p) as browser:
        page = browser.new_page(viewport={'width':1150,'height':750}, reduced_motion='reduce')
        errors = []
        page.set_default_timeout(15000)
        page.on('pageerror', lambda exc: errors.append(str(exc)))
        page.on('console',lambda msg: print(msg.text[:180]) if msg.type=='error' else None)
        page.route('**/kyiv/main.js',lambda route: route.fulfill(content_type='text/javascript',body=MAIN))
        page.goto(base+'/#/world?city=kyiv')
        frame=page.wait_for_selector('#wd-frame').content_frame()
        frame.wait_for_function('window.testOpen && window.frameElement.cityWorld.snapshot?.residents.length > 0')

        # Closing an in-flight read cannot re-open the panel or schedule a later frame.
        held=[]
        def hold(route):
            held.append(route)
        page.route('**/api/events?**',hold)
        frame.evaluate('testOpen()')
        page.wait_for_timeout(150)
        assert len(held)==1
        frame.click('#follow-exit')
        held[0].abort()
        page.unroute('**/api/events?**',hold)
        assert not frame.locator('#follow').count()
        assert frame.evaluate('flights.length')==0
        print('Delayed response cancelled')

        frame.evaluate('testOpen()')
        frame.fill('#follow-search','17')
        frame.click('[data-resident="17"]')
        frame.select_option('#follow-date','2019-02-07')
        # An idle session must not rebuild the play button for wheel events.
        mutations = frame.evaluate("""() => {
          const play=document.querySelector('#follow-play'), changes=new MutationObserver(()=>{});
          changes.observe(play,{attributes:true,childList:true,subtree:true});
          for (let i=0;i<24;i++) document.querySelector('#city').dispatchEvent(new WheelEvent('wheel'));
          const count=changes.takeRecords().length;
          changes.disconnect();
          return count;
        }""")
        assert mutations==0, mutations
        frame.click('[data-home]')
        assert frame.evaluate('flights.length')==1
        frame.click('[data-seq="1421"]')
        assert frame.evaluate('flights.length')==1
        frame.click('[data-seq="1422"]')
        assert frame.evaluate('flights.length')==2
        frame.click('#follow-fold')
        assert not frame.locator('#follow-list').is_visible()
        frame.click('#follow-next')
        caption = frame.locator('#follow-caption').inner_text()
        assert 'Курс' in caption and 'Вечер 18:47' in caption
        frame.click('#follow-fold')
        assert frame.locator('#follow-list').is_visible()
        frame.click('#follow-change')
        frame.fill('#follow-search','H')
        frame.press('#follow-search','h')
        assert not frame.evaluate("document.body.classList.contains('clean')")
        frame.press('#follow-search','Escape')
        assert not frame.locator('#follow').count()
        print('Input isolation and two distinct district controls')

        frame.evaluate("""() => {
          const h=window.frameElement, before=h.cityWorld.snapshot;
          const row=before.residents.find(r=>r.id===17);
          h.cityWorld={snapshot:{...before,residents:[
            {...row,district:null,name:'<img src="x" onerror="throw 5">'},
            {...row,id:100000}, {...row,id:100001,city:null}
          ]}};
        }""")
        frame.evaluate('testOpen()')
        frame.wait_for_selector('[data-resident="17"]')
        assert frame.locator('[data-resident]').count()==2
        assert frame.locator('#follow img').count()==0
        frame.click('[data-resident="17"]')
        frame.click('[data-home]')
        assert frame.evaluate('flights.length')==2
        assert 'Район не подтверждён' in frame.locator('#follow-caption').inner_text()
        frame.click('#follow-change')
        frame.click('[data-resident="100000"]')
        assert frame.locator('#follow-play').is_disabled()
        assert 'неизвестно' in frame.locator('#follow-list').inner_text()
        frame.click('#follow-exit')
        print('Unknown city, district, no-event actor, name as text')

        # A hidden iframe can be kept alive on navigation.
        frame.evaluate('testOpen()')
        frame.click('[data-resident="17"]')
        frame.click('#follow-play')
        page.evaluate("location.hash='#/world?city=odesa'")
        frame.wait_for_selector('#follow',state='detached')
        assert not frame.evaluate("document.body.matches('.following,.follow-veil')")
        assert not errors,errors
        print('Hidden iframe cleaned up')
        page.evaluate("location.hash='#/world?city=kyiv'")
        page.wait_for_selector('#wd-frame',state='visible')
        frame.evaluate('testOpen()')
        frame.wait_for_selector('#follow-search')
        frame.evaluate("document.body.classList.add('indoors')")
        frame.wait_for_selector('#follow',state='detached')
        assert not errors,errors
        print('Indoor transition closes the session')


if __name__=='__main__':
    run(sys.argv[1])
