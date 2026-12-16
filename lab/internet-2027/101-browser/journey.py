"""Acceptance from R6 Social. Only disposable saves, no mocked UI or network replies."""
import argparse
import json
import os
from pathlib import Path
import shutil
import tempfile
import time

from playwright.sync_api import sync_playwright

from desktop import api, client, desktop, free_port, snapshot, spawn, WIDTHS


class UI:
    def __init__(self, ctx, base, width, screens=None):
        self.ctx, self.base, self.width, self.screens = ctx, base, width, screens
        self.call = api(ctx, base)
        self.errors, self.writes = [], []
        self.p = ctx.pages[0]
        self.p.set_default_timeout(7500)
        self.p.on('pageerror', lambda e: self.errors.append(str(e)))
        self.p.on('request', self.watch)
        self.panel = self.p.locator('.b101')
        self.cdp = ctx.new_cdp_session(self.p)

    def watch(self, r):
        if r.url.startswith('http') and not r.url.startswith(self.base+'/'):
            self.errors.append('External: '+r.url)
        if r.method != 'GET' and r.url.startswith(self.base+'/api/'):
            self.writes.append(r.url.split('/api/')[1])

    def heap(self):
        self.cdp.send('HeapProfiler.collectGarbage')
        return self.cdp.send('Runtime.getHeapUsage')['usedSize']

    def field(self, action):
        return self.panel.locator('[data-b101="'+action+'"]')

    def screen(self, kind):
        self.p.locator('.b101[data-screen="'+kind+'"]').wait_for()
        assert self.panel.evaluate('e=>e.scrollWidth<=e.clientWidth+1 && e.clientWidth<=innerWidth')
        assert self.p.evaluate('document.documentElement.scrollWidth<=innerWidth')
        assert not self.errors, self.errors

    def shoot(self, name):
        if self.screens:
            self.p.evaluate('document.fonts.ready')
            self.p.screenshot(path=self.screens/f'{self.width}-{name}.jpg', quality=84, animations='disabled')

    def ready(self, action, kind):
        self.field(action).first.press('Enter')
        self.screen(kind)

    def nav(self, name='browser'):
        self.p.locator('#play-open').click()
        self.p.locator('[data-nav="'+name+'"]').press('Enter')

    def url(self, address, new=False):
        self.field('address').fill(address)
        self.field('address').press('Control+Enter' if new else 'Enter')

    def tabs(self):
        return self.panel.get_by_role('tab').count()

    def tick(self):
        start = time.perf_counter()
        with self.p.expect_response(lambda r: r.url.endswith('/api/run')) as response:
            self.p.keyboard.press('Alt+1')
        assert response.value.ok, response.value.status
        self.p.wait_for_function('__aiw.R.world.value.now_minutes===11520 && !__aiw.state.run.active')
        return round((time.perf_counter()-start)*1000, 1)

    def info(self):
        print('FAIL', self.width, self.p.url, self.errors, self.writes,
              self.p.locator('body').inner_text()[:900], flush=True)


def first(ui, seed):
    p, call = ui.p, ui.call
    world = spawn(call, seed)
    wid = world['world_id']
    clone = call('/app/api/worlds/'+wid+'/duplicate', dict(name=f'Парк {seed}', reseed=False))['id']
    assert clone != wid
    before = snapshot(call)
    p.goto(ui.base+'/#/social')
    entry = p.locator('[data-browser-post]').first
    entry.wait_for()
    post_id = int(entry.get_attribute('data-browser-post'))
    post = next(x for x in world['posts'] if x['id']==post_id)
    post_path = '/post/'+str(post_id)
    author = '/person/'+str(post['author'])
    initial = ui.heap()
    started = time.perf_counter()
    entry.press('Enter')
    ui.screen('post')
    open_ms = round((time.perf_counter()-started)*1000,1)
    assert ui.field('address').input_value() == post_path
    assert ui.panel.locator('p[dir]').text_content() == post['text']
    assert ui.tabs() == 1
    ui.ready('star','post')
    assert ui.field('star').get_attribute('aria-pressed')=='true'
    ui.ready('aside','person')
    assert ui.tabs()==2 and ui.field('address').input_value()==author
    ui.field('switch').nth(0).press('Enter')
    ui.screen('post')
    ui.panel.locator('article [data-b101=aside]').first.press('Enter')
    ui.screen('post')
    other = ui.field('address').input_value()
    assert ui.tabs()==3 and other!=post_path
    ui.shoot('tabs')
    ui.field('switch').nth(2).press('Delete')
    ui.screen('person')
    assert ui.tabs()==2
    ui.ready('reopen','post')
    assert ui.field('address').input_value()==other and ui.tabs()==3
    ui.field('switch').nth(2).press('Home')
    ui.screen('post')
    assert ui.field('address').input_value()==post_path
    ui.ready('home','home')
    bottom = ui.panel.locator('article [data-b101=link]').last
    bottom.focus()
    bottom.evaluate("e=>e.scrollIntoView({block:'center',behavior:'instant'})")
    scroll = p.locator('#view').evaluate('e=>e.scrollTop')
    assert scroll>0
    bottom.press('Enter')
    ui.screen('post')
    p.keyboard.press('Alt+ArrowLeft')
    ui.screen('home')
    p.wait_for_timeout(120)
    delta = p.locator('#view').evaluate('e=>e.scrollTop')-scroll
    assert abs(delta)<=1, (scroll,delta)
    assert bottom.evaluate('e=>document.activeElement===e')
    ui.ready('forward','post')
    ui.ready('history','history')
    ui.field('filter').fill(post_path)
    hit = ui.panel.locator('li:not([hidden]) button').filter(has_text=post_path).first
    ui.shoot('history')
    hit.press('Enter')
    ui.screen('post')
    assert ui.field('address').input_value()==post_path
    p.keyboard.press('/')
    assert ui.field('address').evaluate('e=>document.activeElement===e')
    ui.url(author)
    ui.screen('person')
    assert ui.panel.locator('h1').inner_text()==post['author_name']
    ui.url(post['author_name'])
    if sum(r['name']==post['author_name'] for r in world['residents'])>1:
        ui.screen('results')
        ui.field('dismiss').press('Enter')
    ui.screen('person')
    ui.ready('saved','saved')
    ui.field('visit').first.press('Enter')
    ui.screen('post')
    assert ui.field('address').input_value()==post_path
    ui.field('profile').select_option('1')
    ui.screen('home')
    assert ui.tabs()==1 and '0' in ui.field('saved').inner_text()
    ui.url(author,new=True)
    ui.screen('person')
    assert ui.tabs()==2
    ui.field('profile').select_option('0')
    ui.screen('post')
    assert ui.tabs()==3 and ui.field('address').input_value()==post_path
    assert ui.field('star').get_attribute('aria-pressed')=='true'
    ui.ready('home','home')
    ui.shoot('home')
    ui.ready('back','post')
    end = ui.heap()
    assert snapshot(call)==before and not ui.writes, ui.writes
    assert not ui.errors, ui.errors
    return dict(seed=seed,width=ui.width,world_id=wid,clone=clone,post=post_id,
                before=before,open_ms=open_ms,scroll=scroll,delta=delta,base_heap=initial,end_heap=end)


def second(ui, result):
    p, call = ui.p, ui.call
    wid, clone = result['world_id'], result['clone']
    call('/app/api/worlds/'+wid+'/open',{})
    assert snapshot(call)==result['before']
    p.goto(ui.base+'/#/browser')
    ui.screen('post')
    assert ui.tabs()==3 and ui.field('address').input_value()=='/post/'+str(result['post'])
    assert ui.field('star').get_attribute('aria-pressed')=='true'
    ui.field('worlds').click()
    p.locator(f'.slot[data-id="{clone}"] [data-a=play]').click()
    p.locator('#play-open').wait_for()
    assert call('/api/world')['world_id']==clone
    ui.nav()
    ui.screen('home')
    assert ui.tabs()==1 and '0' in ui.field('saved').inner_text()
    ui.ready('history','history')
    assert not ui.field('visit').count()
    ui.ready('dismiss','home')
    assert snapshot(call)==result['before'] and not ui.writes
    result['day_on_ms']=ui.tick()
    after = snapshot(call)
    assert after['minute']==11520 and after['digest']!=result['before']['digest']
    ui.screen('home')
    p.evaluate("localStorage.setItem('aiw.browser101','off')")
    call('/app/api/worlds/'+wid+'/open',{})
    p.goto(ui.base+'/?off=1#/social')
    p.locator('.sx-post').first.wait_for()
    assert not p.evaluate('__aiw.PAGES.includes("browser")')
    assert not p.locator('[data-nav=browser],[data-browser-post]').count()
    assert snapshot(call)==result['before']
    result['day_off_ms']=ui.tick()
    assert snapshot(call)==after
    assert ui.writes==['run','run'], ui.writes
    assert not ui.errors, ui.errors
    result['after']=after
    return result


def session(pw, port, tmp, width, seed, screens=None):
    profile = tmp/'profile'
    original, copied = tmp/'original', tmp/'reopened'
    for attempt in range(2):
        if attempt:
            shutil.copytree(original,copied)
        with desktop(copied if attempt else original,port) as base:
            ctx = client(pw, profile, width)
            ui = UI(ctx,base,width,screens)
            try:
                if attempt:
                    return second(ui,result)
                result = first(ui,seed)
            except Exception:
                ui.info()
                raise
            finally:
                ctx.close()


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--seed',type=int,default=101001)
    parser.add_argument('--widths',nargs='+',type=int,default=WIDTHS)
    parser.add_argument('--screens',type=Path)
    args=parser.parse_args()
    if args.screens:
        args.screens.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        for i,width in enumerate(args.widths):
            with tempfile.TemporaryDirectory() as root:
                r = session(pw,free_port(),Path(root),width,args.seed+i,args.screens)
                print(json.dumps(r),flush=True)
