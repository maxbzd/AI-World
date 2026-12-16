"""Keyboard, stale read/write, lost response and recovery on real local R6 Desktop."""
import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from playwright.sync_api import sync_playwright, expect
from desktop import desktop
from verify import PRICE, accounts, read


def key(p, name):
    p.get_by_role('button', name=name, exact=True).first.press('Enter')


def enter(p, g, who):
    p.goto(g.url+'/#/people?r='+str(who))
    p.get_by_role('link', name='Магазины', exact=True).press('Enter')
    expect(p.locator('#shelf')).to_be_visible()


def act(p, who):
    key(p,'Режим Бога · №'+str(who))
    expect(p.locator('#shelf')).to_be_visible()
    expect(p.locator('#scope')).to_contain_text('за жителя №'+str(who))


def shot(p, width, path, label):
    p.evaluate('document.fonts.ready')
    assert p.evaluate('document.documentElement.scrollWidth <= innerWidth')
    if not path:
        return
    path.mkdir(exist_ok=True, parents=True)
    p.evaluate('scrollTo(0,0)')
    p.screenshot(path=path/f'{width}-{label}.jpg',full_page=True,quality=80)


def confirm(p):
    key(p,'Подтвердить')
    expect(p.locator('#notice')).to_contain_text('Записано')


def publish(p, name, value, auction=False):
    key(p,'Выставить товар')
    p.locator('[name=variant]').fill(name)
    p.locator('[name=price]').fill(value)
    p.locator('[name=handmade]').press('Space')
    if auction:
        p.locator('[name=duration]').select_option('1440')
    key(p,'Проверить')
    confirm(p)


def exercise(g, seed, browser, width, path):
    errors, remote = [], []
    p = browser.new_page(viewport=dict(width=width,height=850), locale='ru', reduced_motion='reduce')
    p.on('pageerror',lambda e: errors.append(str(e)))
    p.on('request',lambda r: remote.append(r.url) if r.url.startswith('http') and not r.url.startswith(g.url+'/') else None)
    p.set_default_timeout(12000)
    g.start(seed)
    before=g.state()
    enter(p,g,g.owner)
    expect(p.locator('.empty')).to_contain_text('Пока нет партий')
    assert not p.get_by_role('button',name='Купить').count()
    act(p,g.owner)
    publish(p,'Серия 01 / ручная сборка','123.45',True)
    publish(p,'Серия 02 / малый тираж','145.20')
    quote=g.state()
    assert accounts(before,quote)==[0]*6
    assert quote['head']==before['head']+2
    assert [x['available'] for x in read(g)['offers']]==[1,1]
    p.get_by_role('link',name='В досье').press('Enter')
    p.locator('.rh-actions').wait_for()
    enter(p,g,g.buyer)
    p.locator('#search').fill('несуществующий')
    expect(p.locator('.empty')).to_contain_text('Нет совпадений')
    p.locator('#search').fill('сЕрия 01')
    expect(p.locator('#cards article')).to_have_count(1)
    p.locator('#search').fill('')
    p.locator('#max').fill('130')
    expect(p.locator('#cards article')).to_have_count(1)
    p.locator('#max').fill('')
    p.locator('#channel').select_option('amazon')
    p.locator('#cards .shop').first.press('Enter')
    expect(p.locator('#shop')).to_have_value('1')
    expect(p.locator('#channel')).to_have_value('workshop')
    p.locator('#shop').select_option('')
    p.locator('#channel').select_option('etsy')
    expect(p.locator('#cards article')).to_have_count(2)
    key(p,'К сравнению')
    key(p,'К сравнению')
    key(p,'Сравнить · 2 из 3')
    expect(p.locator('#comparison article')).to_have_count(2)
    expect(p.locator('#comparison')).to_contain_text('Дороже на 21,75')
    expect(p.locator('#cards')).to_be_hidden()
    assert g.state()==quote
    if width==1440:
        shot(p,width,path,'compare')
    key(p,'Скрыть сравнение')
    p.locator('#channel').select_option('ebay')
    expect(p.locator('#cards article')).to_have_count(1)
    act(p,g.buyer)
    p.get_by_label('Ваша ставка').fill('126.90')
    key(p,'Поставить')
    key(p,'Отмена')
    assert g.state()==quote
    key(p,'Поставить')
    confirm(p)
    expect(p.locator('#cards')).to_contain_text('Ваша ставка лидирует')
    assert accounts(quote,g.state())==[0]*6
    if width==390:
        shot(p,width,path,'bid')
    g.step()
    # The old tab still thinks bidding is open. A stale cancellation must fail.
    key(p,'Отозвать ставку')
    key(p,'Подтвердить')
    expect(p.locator('#notice')).to_contain_text('Мир изменился')
    expect(p.locator('#cards')).to_contain_text('Выкупить')
    if width==768:
        shot(p,width,path,'deadline')
    won=g.state()
    p.get_by_role('button',name='Выкупить',exact=False).press('Enter')
    confirm(p)
    assert accounts(won,g.state())==[0,-12690,0,0,12690,0]
    p.locator('#channel').select_option('rozetka')
    p.locator('#available').press('Space')
    expect(p.locator('#cards article')).to_have_count(1)
    # Lose only the HTTP response after the real server committed the purchase.
    def lose(route):
        response=route.fetch()
        assert response.ok and response.json()['accepted']
        route.abort()
    p.route('**/api/stores',lose,times=1)
    key(p,'Купить')
    key(p,'Подтвердить')
    expect(p.locator('#notice')).to_contain_text('Ответ не получен')
    paid=g.state()
    key(p,'Проверить квитанцию')
    expect(p.locator('#notice')).to_contain_text('Уже записано')
    assert g.state()==paid and accounts(won,paid)==[0,-27210,0,0,27210,0]
    # Real response B must not be overwritten by old response A.
    late=[]
    def delay(route):
        late.append((route,route.fetch()))
    p.route('**/api/stores/desk',delay,times=1)
    key(p,'Обновить')
    expect(p.locator('#notice')).to_contain_text('Загрузка')
    p.wait_for_timeout(100)
    assert late
    g.call('/api/god',dict(targets=[g.other],ops=[dict(op='add_cash',uah=1)]))
    key(p,'Обновить')
    expect(p.locator('#shelf')).to_be_visible()
    mark='СТАРАЯ ВИТРИНА'
    body=late[0][1].json()
    body['offers'][0]['variant']=mark
    late[0][0].fulfill(json=body)
    p.locator('#available').press('Space')
    expect(p.locator('#cards article')).to_have_count(2)
    p.wait_for_timeout(100)
    assert mark not in p.locator('main').inner_text()
    p.route('**/api/stores/desk',lambda r:r.abort(),times=1)
    key(p,'Обновить')
    expect(p.locator('#notice')).to_contain_text('Не удалось')
    expect(p.locator('#cards article')).to_have_count(0)
    key(p,'Обновить')
    expect(p.locator('#shelf')).to_be_visible()
    assert not errors and not remote, (errors,remote)
    p.close()
    return dict(seed=seed,width=width,before=before['head'],after=paid['head'],
                buyer_minor=-27210,till_minor=27210,ui_errors=errors,external=remote,
                stale='rejected',retry='replayed',late='ignored')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--shots',type=Path)
    parser.add_argument('--seed',type=int,default=140001)
    parser.add_argument('--width',type=int)
    a=parser.parse_args()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM'),headless=True)
        for i,width in enumerate([a.width] if a.width else [390,768,1440]):
            with TemporaryDirectory() as profile,desktop(profile) as g:
                start=time.perf_counter()
                result=exercise(g,a.seed+i,browser,width,a.shots)
                result['ms']=round(1000*(time.perf_counter()-start),2)
                print(json.dumps(result),flush=True)
        browser.close()
