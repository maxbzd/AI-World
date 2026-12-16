"""Headless, real local Chromium. No network outside the two loopback servers."""
import argparse
import contextlib
import functools
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright

LAB = Path('lab/world-v7-social/84-formats')


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@contextlib.contextmanager
def local():
    http = ThreadingHTTPServer(('127.0.0.1', 0),
        functools.partial(Quiet, directory=os.getcwd()))
    th = threading.Thread(target=http.serve_forever, daemon=True)
    th.start()
    try:
        yield 'http://127.0.0.1:' + str(http.server_port)
    finally:
        http.shutdown()
        http.server_close()
        th.join()


def snap(page, label):
    page.evaluate('document.fonts.ready')
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    for card in page.locator('article[data-post]:visible').all():
        assert card.evaluate('x => x.scrollWidth<=x.clientWidth+1')
    if args.out:
        page.screenshot(path=args.out/(label+'.jpg'), quality=82, animations='disabled')


def tab(browser, width):
    page=browser.new_page(viewport=dict(width=width, height=920 if width>500 else 844),
                          locale='ru-RU', reduced_motion='reduce')
    page.set_default_timeout(10000)
    errors=[]
    page.on('pageerror',lambda exc:errors.append(str(exc)))

    def intercept(route):
        if urlparse(route.request.url).hostname != '127.0.0.1':
            errors.append('external request: '+route.request.url)
            route.abort()
        else:
            route.continue_()
    page.route('**/*', intercept)
    return page, errors


def demo(browser, base, width):
    page, errors=tab(browser,width)
    page.goto(f'{base}/{LAB}/demo.html'+('?held' if args.held else ''))
    def click(label):
        page.get_by_role('button',name=label,exact=True).first.click()
    def search(text):
        field=page.get_by_role('searchbox')
        field.fill(text)
        field.press('Enter')
    def expect(*post_ids):
        got=[int(v) for v in page.locator('article').evaluate_all('xs=>xs.map(x=>x.dataset.post)')]
        assert got == [i+off for i in post_ids], (got,post_ids)
        assert not page.locator('video,audio,iframe,object').count()
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    off=880 if args.held else 0
    name='Данило' if args.held else 'Мира'
    page.wait_for_selector('article')
    page.keyboard.press('Tab')
    assert page.evaluate("document.querySelector('main').shadowRoot.activeElement.tagName==='BUTTON'")
    page.keyboard.press('Enter')
    expect(111,101)
    if width==1440: snap(page,'01-quote')
    click('Источник · '+name)
    expect(101)
    click('Назад')
    click('К оригиналу №'+str(101+off))
    expect(101)
    click('Threads')
    expect(102)
    assert page.locator('.reply.nested').count()==1
    if width==768: snap(page,'02-thread')
    click('Instagram')
    expect(123,113,103)
    if width==1440: snap(page,'03-grid')
    click('Открытия')
    expect()
    click('TikTok')
    expect(104,114)
    if width==390: snap(page,'04-video')
    click('YouTube')
    expect(125,115)
    search('акустика')
    expect(105)
    if width==768: snap(page,'05-archive')
    click('За кулисами · №1')
    expect(105,125)
    click('Telegram')
    expect(106)
    if width==768: snap(page,'06-channel')
    click('Комната 601')
    expect(116)
    click('Личные')
    expect(126)
    click('Discord')
    expect(107)
    click('Комната 702')
    expect(117)
    if width==390: snap(page,'07-room')
    search('twitter')
    expect(111,101)
    assert not errors,errors
    print('component',width,'held' if args.held else 'pilot','ok',flush=True)
    page.close()


def desktop(browser, base, seed):
    page,errors=tab(browser,1440)
    def req(path, body=None):
        r=page.request.get(base+path) if body is None else page.request.post(
            base+path, data=body,headers={'X-AIWorld':'1'})
        assert r.ok, r.text()
        return r.json()
    world=req('/app/api/worlds',dict(name='Архив '+str(seed),residents=60,seed=seed))['id']
    page.goto(base+'/#/social')
    page.wait_for_selector('.rd-social')
    assert not page.locator('[data-archive84]').count()
    with page.expect_response(lambda r:'/api/run' in r.url) as response:
        page.locator('[data-run=month]:visible').first.click()
    assert response.value.ok
    page.wait_for_selector('.sx-post')
    def snapshot():
        w=req('/api/world')
        return [w['digest'],req('/api/events?after=0&limit=1')['head_seq']]
    before=snapshot()
    page.goto(base+'/?formats84=1#/social')
    page.wait_for_selector('[data-archive84] article')
    page.wait_for_timeout(1100)
    actual=page.locator('.sx-post .sx-text').first.inner_text()
    assert actual and page.locator('[data-archive84] .copy').first.inner_text()==actual
    assert page.locator('[data-archive84] article').count()==3
    snap(page,'08-desktop')
    assert snapshot()==before
    req('/app/api/world/close',{})
    req('/app/api/worlds/'+world+'/open',{})
    page.goto(base+'/#/social')
    page.reload()
    page.wait_for_selector('.sx-post')
    assert not page.locator('[data-archive84]').count()
    assert page.locator('.sx-post .sx-text').first.inner_text()==actual
    assert snapshot()==before
    assert not errors,errors
    page.close()
    print(json.dumps(dict(desktop_seed=seed,digest=before[0],events=before[1],unchanged=True)),flush=True)


def integration(browser):
    with tempfile.TemporaryDirectory() as tmp:
        # Only patch our throwaway copy, never a shared page or real profile.
        root=Path(tmp)
        for name in ('data','providers.toml','app','viewer'):
            part=Path(name)
            if name=='viewer':
                shutil.copytree(part,root/part,ignore=shutil.ignore_patterns('data','.git'))
            elif part.exists():
                (root/part).symlink_to(part.resolve())
        subprocess.run(['git','apply',str((LAB/'mount.patch').resolve())],cwd=root,check=True)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port=sock.getsockname()[1]
        env=dict(os.environ,AIWORLD_HOME=str(root))
        env.pop('AIWORLD_SOCIAL',None)
        proc=subprocess.Popen([args.desktop.resolve(),'--no-browser','--data',str(root/'profile'),
            '--port',str(port)],env=env,cwd=root,stdout=subprocess.DEVNULL)
        try:
            time.sleep(1)
            desktop(browser,'http://127.0.0.1:'+str(port),84073 if args.held else 84001)
        finally:
            proc.terminate()
            proc.wait(timeout=5)


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--desktop',type=Path)
    ap.add_argument('--out',type=Path)
    ap.add_argument('--held',action='store_true')
    args=ap.parse_args()
    if args.out:
        args.out.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw, local() as base:
        browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM'),headless=True,
             args=['--disable-dev-shm-usage'])
        print('Chromium',browser.version,flush=True)
        for width in [390,768,1440]:
            demo(browser,base,width)
        if args.desktop:
            integration(browser)
        browser.close()
