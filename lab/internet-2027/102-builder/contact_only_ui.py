"""One keyboard check: a contact-only release remains withdrawable while hidden."""
import json
import os
import sys
import tempfile
from playwright.sync_api import sync_playwright

from desktop import call, desktop
from journey import add, commit, enter, press


def check(browser, seed):
    with tempfile.TemporaryDirectory(prefix='r6-contact-only-') as profile, desktop(profile) as base:
        writer, reader = (browser.new_page(viewport={'width':390, 'height':850},
                                           reduced_motion='reduce') for _ in range(2))
        created=call(writer.request,base,'/app/api/worlds',
                     dict(name='Окно связи',residents=16,seed=seed))
        owner=next(x['id'] for x in call(writer.request,base,'/api/world')['residents'] if x['age']>=18)
        index='/api/builder?world_id='+created['id']
        enter(writer,base,owner)
        press(writer,'Создать страницу')
        writer.get_by_label('Заголовок страницы').fill('Связаться с мастерской')
        add(writer,'contacts')
        writer.locator('fieldset[data-kind=text]').get_by_role('button',name='Убрать блок').press('Enter')
        commit(writer,'Создать черновик')
        commit(writer,'Опубликовать')
        assert not call(writer.request,base,index)['data']
        assert not writer.get_by_role('link',name='Смотреть выпуск 1').count()
        writer.get_by_text('закрыт для читателей',exact=False).wait_for()

        commit(writer,'Показывать владельца и контакты')
        link=writer.get_by_role('link',name='Смотреть выпуск 1').get_attribute('href')
        reader.goto(base+link)
        reader.get_by_text(f'Житель №{owner}',exact=True).wait_for()
        scoped=link.replace('/builder.html?', '/api/builder?')
        published=call(reader.request,base,scoped)['data']['published_seq']

        writer.bring_to_front()
        commit(writer,'Скрыть владельца и контакты')
        assert call(reader.request,base,scoped)['data'] is None
        writer.get_by_text('закрыт для читателей',exact=False).wait_for()
        commit(writer,'Снять с публикации')
        commit(writer,'Показывать владельца и контакты')
        assert not call(reader.request,base,index)['data']
        assert call(reader.request,base,scoped)['data'] is None
        reader.goto(base+link)
        reader.get_by_text('Версия не найдена или закрыта.',exact=True).wait_for()
        assert not reader.locator('article.publication').count()
        writer.close()
        reader.close()
        return dict(seed=seed,width=390,published=published,default_closed=True,grant_opened=True,
                    revocation_closed=True,withdrawal_while_hidden=True,regrant_does_not_restore=True)


if __name__=='__main__':
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM'),headless=True,
                                   args=['--disable-dev-shm-usage'])
        print(json.dumps(check(browser,int(sys.argv[1]))))
        browser.close()
