"""Two publication paths, same engine, no unconfirmed edits."""
import json
import os
import sys
import tempfile

from playwright.sync_api import sync_playwright

from desktop import call, desktop
from journey import commit, enter, press


def diary(p, base, seed):
    w = call(p.request,base,'/app/api/worlds',dict(name='Тетрадь',residents=16,seed=seed))
    actor = next(x["id"] for x in call(p.request,base,"/api/world")["residents"] if x["age"]>=18)
    enter(p,base,actor)
    p.get_by_text('Wix · визуальный редактор в AI World').wait_for()
    for i in [1,2]:
        press(p,'Запись в WordPress')
        assert not p.locator("fieldset").count()
        p.get_by_label("Заголовок страницы").fill(f"Заметка {i}")
        p.get_by_label("Запись для дневника").fill(f"Мой день {i}")
        commit(p,'Создать черновик')
        commit(p,'Опубликовать')
        scope=f'/api/builder?world_id={w["id"]}&diary_owner={actor}'
        assert len(call(p.request,base,scope)['data']) == i-1
        commit(p,'Показывать владельца и контакты')
        assert len(call(p.request,base,scope)['data']) == i
        press(p,'← К списку')
    press(p,'Создать страницу')
    p.get_by_label('Заголовок страницы').fill('Новый вид')
    p.locator('[name=text]').fill('Начало')
    p.get_by_label('Вид блока').select_option('contacts')
    press(p,'+ Добавить блок')
    press(p,'↑ Выше')
    assert p.locator('article section').first.get_attribute('class')=='contacts'
    commit(p,'Создать черновик')
    commit(p,'Опубликовать')
    press(p,'← К списку')
    press(p,'К публикациям')
    p.locator('.tile').nth(2).wait_for()
    assert p.locator('.tile').count()==3
    p.get_by_role('button',name='Дневник WordPress · №'+str(actor)).first.press('Enter')
    p.get_by_role('heading',name='WordPress · дневник №'+str(actor)).wait_for()
    assert p.locator('.tile a').all_inner_texts()==['Заметка 2','Заметка 1']
    p.locator('.tile a').first.press('Enter')
    p.get_by_text('Мой день 2').wait_for()
    print(json.dumps({'world':w['id'],'seed':seed,'actor':actor,'published':3,'diary':[2,1],'mixed_excluded':True}))


with tempfile.TemporaryDirectory() as data, sync_playwright() as pw, desktop(data) as base:
    browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM'),headless=True)
    p=browser.new_page(viewport={"width":768,"height":850},reduced_motion="reduce")
    p.set_default_timeout(8000)
    diary(p,base,int(sys.argv[1]))
    browser.close()
