"""No mock server or direct write API: play a new R6 world with the rendered controls."""
import argparse, json, os, socket, sqlite3, subprocess, tempfile, time
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import sync_playwright, expect

def main():
    p = argparse.ArgumentParser(__doc__)
    for k in ('stock', 'server', 'pack', 'viewer', 'shots'): p.add_argument('--'+k, required=True)
    p.add_argument('--chromium', default='/usr/bin/chromium')
    p.add_argument('--seed', type=int, default=17341)
    a = p.parse_args()
    shots = Path(a.shots); shots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        db = Path(td)/'club.sqlite'
        subprocess.run([a.stock, 'new', '--db', str(db), '--pack', a.pack, '--seed', str(a.seed), '--residents', '8'], check=True, stdout=subprocess.DEVNULL)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        origin = 'http://127.0.0.1:'+str(port)
        env = os.environ | {'AIWORLD_MIND':'mock', 'AIWORLD_CLUBS':'1', 'AIWORLD_CLUB_HERO':'2'}
        with (Path(td)/'host.log').open('w+') as log:
            host = subprocess.Popen([a.server, '--db', str(db), '--pack', a.pack, '--static', a.viewer, '--port',str(port)], env=env, stdout=log,stderr=log)
            try:
                for _ in range(300):
                    if host.poll() is not None: log.seek(0); raise RuntimeError(log.read()[-2000:])
                    try:
                        with urlopen(origin+'/api/clubs', timeout=2) as res:
                            if json.load(res).get('story') is True: break
                    except OSError: time.sleep(.1)
                else: raise RuntimeError('no readable native club start')
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(executable_path=a.chromium,args=['--no-sandbox'])
                    try:
                        page=browser.new_page(viewport={'width':1180,'height':900})
                        page.set_default_timeout(20000)
                        page.goto(origin+'/#/social',wait_until='domcontentloaded')
                        page.get_by_role('link', name='Кружки города',exact=True).click()
                        button=lambda name: page.get_by_role('button',name=name,exact=True)
                        button('Получить сюжетное письмо').click()
                        invitations=page.locator('section').filter(has=page.get_by_role('heading',name='Личные приглашения',exact=True))
                        expect(invitations.get_by_role('button',name='Принять')).to_have_count(2)
                        page.screenshot(path=str(shots/'player-invitations.png'))
                        invitations.locator('p').filter(has_text='Комната эха').get_by_role('button',name='Принять').click()
                        button('Комната эха').click()
                        msg='Репетиция перед дождём'
                        page.get_by_label('Реплика о работе').fill(msg)
                        button('Опубликовать').click()
                        expect(page.get_by_text('Голос 2: '+msg,exact=True)).to_be_visible()
                        page.screenshot(path=str(shots/'player-discussion.png'))
                        page.reload(wait_until='domcontentloaded')
                        button('Комната эха').click()
                        expect(page.get_by_text('Голос 2: '+msg,exact=True)).to_be_visible()
                        button('Выйти из кружка').click()
                        expect(page.get_by_role('heading',name='Недоступно',exact=True)).to_be_visible()
                        expect(page.get_by_text('Голос 2: '+msg,exact=True)).to_have_count(0)
                        page.screenshot(path=str(shots/'player-left.png'))
                        assert page.evaluate("document.body.scrollWidth <= innerWidth")
                    finally: browser.close()
                with sqlite3.connect(db) as c:
                    operations=[v[0] for v in c.execute("SELECT json_extract(payload,'$.record.action.op') FROM events WHERE kind='club_move' ORDER BY seq")]
                    assert operations==['story','accept','discuss','leave'],operations
                print(json.dumps({'seed':a.seed,'view':'real native R6, loopback Chromium','residents':8,'actions':operations,'reloaded_post':True,'no_read_after_leave':True,'screens':3}))
            finally: host.terminate(); host.wait(10)
if __name__=='__main__': main()
