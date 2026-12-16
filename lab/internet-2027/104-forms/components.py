"""Probe stale links and role boundaries; exercise the four non-calendar components."""
from pathlib import Path
import json
import os
import sys
import tempfile

from playwright.sync_api import sync_playwright
from host import launch, call
from journey import wait, press


def scenario(browser, base, seed, width):
    def tab():
        return browser.new_page(viewport=dict(width=width,height=850),locale='ru')
    p=tab()
    q=tab()
    errors=[]
    for tab in (p,q):
        tab.set_default_timeout(8000)
        tab.on('pageerror',lambda error:errors.append(str(error)))
    init=call(p.request,base,'/app/api/worlds',dict(name='Город '+str(seed),seed=seed,residents=16))
    w=call(p.request,base,'/api/world')
    owner,other=[r['id'] for r in w['residents'] if r['age']>=18 and r['cash_uah']>130][:2]
    address=base+'/forms.html?world_id='+init['id']
    p.goto(address+'&actor='+str(owner))
    press(p,'Войти в режим Бога')
    read=lambda:call(p.request,base,'/api/forms?world_id='+init['id'])
    head=read()['revision']
    for i,kind in enumerate(('application','survey','vote','order')):
        press(p,'Обновить')
        press(p,'Создать страницу')
        p.get_by_label('Компонент').select_option(kind)
        title='Набор в мастерскую '+str(i)+' <b>факт</b>'
        p.get_by_label('Название или вопрос').fill(title)
        if kind=='order':
            p.get_by_label('Цена в копейках').fill('1200')
        if kind=='vote':
            p.get_by_label('Первый вариант').fill('Чтение')
            p.get_by_label('Второй вариант').fill('Практика')
        press(p,'Проверить публикацию')
        press(p,'Подтвердить')
        wait(p,title)
        row=p.locator('main > section:first-child article').filter(has_text=title)
        assert row.locator('b').count()==0
        link=row.locator('a').get_attribute('href')
        if i==0:
            q.goto(base+link.replace('version=1','version=invalid'))
            assert q.get_by_text(title).count()==0 and 'ссылка' in q.locator('#status').inner_text().lower()
        q.goto(base+link)
        q.get_by_label('Житель №').fill(str(other))
        press(q,'Войти в режим Бога')
        wait(q,'Расписание и ответы')
        if kind=='order':
            q.get_by_label('Количество').fill('3')
            expected='36,00'
        elif kind=='vote':
            q.get_by_label('Ваш выбор').select_option('1')
            expected='Голос: Практика'
        elif kind=='survey':
            q.get_by_label('Что интересно?').select_option('city')
            q.get_by_label('Есть опыт?').select_option('yes')
            expected='Город · с опытом'
        else:
            q.get_by_label('Роль').select_option('volunteer')
            expected='Роль: Волонтёр'
        press(q,'Проверить условия')
        assert expected in q.locator('dialog').inner_text()
        press(q,'Подтвердить')
        wait(q,'Записано · событие')
        assert expected in q.locator('main > section:nth-child(2)').inner_text()
        assert not q.evaluate('document.documentElement.scrollWidth>innerWidth')
        press(q,'Только наблюдать')
        wait(q,'Наблюдение')
        assert expected not in q.locator('body').text_content()
        assert not read()['entries']
        press(p,'Обновить')
        wait(p,'Расписание и ответы')
        inbox=p.locator('main > section:nth-child(2)')
        if kind=='vote':
            assert expected not in inbox.inner_text() and read()['pages'][-1]['votes']==[0,1]
        else:
            assert expected in inbox.inner_text()
        assert not p.evaluate('document.documentElement.scrollWidth>innerWidth')
    assert read()['revision']==head+8
    p.route('**/api/forms?*',lambda route: route.abort(),times=1)
    press(p,'Только наблюдать')
    wait(p,'Не удалось открыть данные')
    assert p.locator('main article').count()==0
    press(p,'Открыть заново')
    wait(p,'Наблюдение')
    assert p.locator('main article').count()==4
    p.close()
    q.close()
    assert not errors,errors
    print(json.dumps(dict(seed=seed,width=width,components=4,head=head,final=head+8,errors=errors)),flush=True)


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as profile,launch(profile) as (url,_),sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM'))
        for i,width in enumerate((390,768,1440)):
            scenario(browser,url,int(sys.argv[1])+i,width)
        browser.close()
