"""Keyboard and network-loss checks on a private, running R6 client."""
import argparse
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from host import launch, call


def press(p, text):
    p.get_by_role('button', name=text, exact=True).first.press('Enter')


def wait(p, text):
    p.get_by_text(text, exact=False).first.wait_for()


def shot(p, out, width, slug):
    p.evaluate('document.fonts.ready')
    assert p.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert p.evaluate('[...document.querySelectorAll("article,dialog")].every(e=>e.scrollWidth<=e.clientWidth+1)')
    if out:
        out.mkdir(exist_ok=True, parents=True)
        p.evaluate('scrollTo(0,0)')
        p.screenshot(path=out/f'{width}-{slug}.jpg', quality=76, full_page=True)


def scenario(browser, url, width, seed, shots):
    errors, external = [], []
    def tab():
        p = browser.new_page(viewport=dict(width=width, height=900), locale='ru', reduced_motion='reduce')
        p.set_default_timeout(9000)
        p.on('pageerror', lambda e: errors.append(str(e)))
        p.on('request', lambda r: external.append(r.url) if r.url.startswith('http') and
             urlsplit(r.url).netloc != urlsplit(url).netloc else None)
        return p
    owner, a, b = tab(), tab(), tab()
    api = lambda path, data=None: call(owner.request, url, path, data)
    init = api('/app/api/worlds', dict(name=f'Мастерские {seed}', residents=16, seed=seed))
    assert init['opened']
    w = api('/api/world')
    ids = [x['id'] for x in w['residents'] if x['age'] >= 18 and x['cash_uah'] > 130][:3]
    assert len(ids) == 3
    cash = lambda: [round(r['cash_uah']*100) for r in api('/api/world')['residents']]
    before = cash()
    head = lambda: api('/api/events?limit=100')['head_seq']
    initial = head()

    def enter(p, who):
        p.goto(url + '/#/people?r=' + str(who))
        p.get_by_role('link', name='Формы и запись').press('Enter')
        wait(p, 'Наблюдение')
        press(p,'Войти в режим Бога')
        wait(p,'Расписание и ответы')
    enter(owner, ids[0])
    wait(owner,'Пока нет открытых форм.')
    press(owner, 'Создать страницу')
    owner.get_by_label('Название или вопрос').fill('Вечер керамики')
    owner.get_by_label('Цена в копейках').fill('12345')
    press(owner,'Проверить публикацию')
    owner.keyboard.press('Escape')
    assert head() == initial
    press(owner,'Проверить публикацию')
    press(owner,'Подтвердить')
    wait(owner,'Записано · событие')
    shared = owner.get_by_role('link',name='Ссылка на это издание').get_attribute('href')
    assert 'actor=' not in shared
    a.goto(url+shared)
    wait(a,'Вечер керамики')
    assert a.get_by_text('Проверить условия').count() == 0
    a.get_by_label('Житель №').fill(str(ids[1]))
    press(a,'Войти в режим Бога')
    press(a,'Проверить условия')
    assert '123,45' in a.locator('dialog').inner_text()
    press(owner,'Изменить')
    owner.get_by_label('Цена в копейках').fill('12346')
    press(owner,'Проверить публикацию')
    press(owner,'Подтвердить')
    wait(owner,'изд. 2')
    press(a,'Подтвердить')
    wait(a,'Мир или условия изменились.')
    wait(a,'Издание изменилось или закрыто.')
    assert head() == initial + 2
    shot(a, shots, width, 'stale')
    press(a,'Все страницы')
    enter(b,ids[2])
    for p in (a,b):
        press(p,'Проверить условия')
        assert '123,46' in p.locator('dialog').inner_text()
    shot(a,shots,width,'confirm')
    captured=[]
    def lose(route):
        actual = route.fetch()
        assert actual.ok and actual.json()['accepted']
        captured.append(route.request.post_data)
        route.abort()
    a.route('**/api/forms', lose, times=1)
    press(a,'Подтвердить')
    wait(a,'Нет подтверждения.')
    assert len(captured) == 1
    press(b,'Подтвердить')
    wait(b,'Мир или условия изменились.')
    wait(b,'Место занято')
    assert b.locator('main > section:nth-child(2) article').count() == 0
    press(a,'Повторить без изменений')
    wait(a,'Ранее записано')
    wait(a,'Бронь в расписании')
    shot(a,shots,width,'schedule')
    press(owner,'Обновить')
    wait(owner,'Бронь в расписании')
    assert head() == initial+3 and before == cash()
    assert len(api('/api/forms?world_id='+init['id'])['entries']) == 0
    events = [e for e in api('/api/events?limit=100')['events'] if e['kind']=='site_form']
    assert len(events)==3 and all(e['subject'] is None and e['payload']=={'type':'site_form'} for e in events)
    a.reload()
    wait(a,'Наблюдение')
    assert a.locator('main > section:nth-child(2) article').count() == 0
    press(a,'Войти в режим Бога')
    wait(a,'Бронь в расписании')
    press(a,'Отозвать')
    press(a,'Подтвердить')
    wait(a,'Отозвано · событие')
    press(b,'Обновить')
    press(b,'Проверить условия')
    press(b,'Подтвердить')
    wait(b,'Бронь в расписании')
    assert head()==initial+5 and before==cash()
    b.get_by_role('link',name='← В мир').press('Enter')
    b.locator('.drawer .rh-actions').wait_for()
    for p in (a,b,owner):
        p.close()
    assert not errors and not external,(errors,external)
    print(json.dumps(dict(width=width,seed=seed,ids=ids,initial=initial,final=initial+5,
                          lost_response=1, charged=0,errors=errors,external=external)),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('seed',type=int)
    parser.add_argument('--shots',type=Path)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as profile, launch(profile) as (url,_), sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM'))
        for i,width in enumerate((390,768,1440)):
            scenario(browser,url,width,args.seed+i,args.shots)
        browser.close()
