"""Real local UI: publishing, separate grant, revocation and a clean restart."""
import argparse
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import parse_qs, urlparse
from playwright.sync_api import sync_playwright

from desktop import call, desktop
from journey import add, commit, enter, press


def browser_read(page, base, path, named, owner, title):
    page.bring_to_front()
    page.get_by_role('heading', name=title, exact=True).wait_for()
    footer = page.locator('article.publication footer')
    contacts = page.locator('article.publication .contacts')
    if named:
        contacts.get_by_text(f'Житель №{owner}', exact=True).wait_for(timeout=12000)
        assert f'Владелец №{owner}' in footer.inner_text()
    else:
        contacts.wait_for(state='detached', timeout=12000)
        assert 'Владелец №' not in footer.inner_text() and 'Автор правки №' not in footer.inner_text()
    reply = page.request.get(base + path.replace('/builder.html?', '/api/builder?'))
    assert reply.ok and reply.headers['cache-control'] == 'private, no-store'
    release = reply.json()['data']
    assert release['content']['blocks'][0] == {'kind': 'text', 'text': 'Цвет и перспектива.'}
    assert ('owner_id' in release) == ('author' in release) == named
    assert [b['kind'] for b in release['content']['blocks']] == (['text', 'contacts'] if named else ['text'])
    return release


def sample(browser, seed, width, shots):
    with tempfile.TemporaryDirectory(prefix='builder102-consent-') as data:
        with desktop(data) as base:
            teacher, reader = (browser.new_page(viewport={'width':width,'height':850},
                                                reduced_motion='reduce') for _ in range(2))
            teacher.set_default_timeout(8000)
            w = call(teacher.request,base,'/app/api/worlds',dict(name='Курс',residents=16,seed=seed))
            world_id = w['id']
            assert all(not r.get('real') for r in call(teacher.request,base,'/api/world')['residents'])
            owner = next(x['id'] for x in call(teacher.request,base,'/api/world')['residents'] if x['age']>=18)
            scope = f'/api/builder?world_id={world_id}'
            def listed(named):
                [card] = call(reader.request,base,scope)['data']
                assert ('owner_id' in card) == named
                cards = call(reader.request,base,scope+f'&diary_owner={owner}')['data']
                assert cards == ([card] if named else [])
            def head():
                return call(teacher.request,base,'/api/events?limit=1')['head_seq']
            enter(teacher,base,owner)
            press(teacher,'Создать страницу')
            title='Заметка о цвете'
            teacher.locator('[name=route]').fill('/diary')
            teacher.get_by_label('Заголовок страницы').fill(title)
            teacher.locator('[name=text]').fill('Цвет и перспектива.')
            add(teacher,'contacts')
            commit(teacher,'Создать черновик')
            assert teacher.locator('aside .contacts').count()==1
            commit(teacher,'Опубликовать')
            path = teacher.get_by_text('Смотреть выпуск 1',exact=True).get_attribute('href')
            assert 'actor' not in parse_qs(urlparse(path).query)
            reader.goto(base+path)
            original = browser_read(reader,base,path,False,owner,title)
            listed(False)
            published = head()
            press(teacher,'Показывать владельца и контакты')
            press(teacher,'Отмена')
            assert head()==published
            commit(teacher,'Показывать владельца и контакты')
            visible = browser_read(reader,base,path,True,owner,title)
            assert visible['published_seq']==original['published_seq']==published
            listed(True)
            commit(teacher,'Скрыть владельца и контакты')
            assert browser_read(reader,base,path,False,owner,title)==original
            listed(False)
            assert head()==published+2
            if shots:
                shots.mkdir(exist_ok=True,parents=True)
                reader.screenshot(path=shots/f'{width}-redacted.jpg',quality=80)
            teacher.close()
            reader.close()

        with desktop(data) as base:
            after=browser.new_context(viewport={'width':width,'height':850})
            try:
                page=after.new_page()
                call(page.request,base,f'/app/api/worlds/{world_id}/open',{})
                page.goto(base+path)
                assert browser_read(page,base,path,False,owner,title)==original
                assert call(page.request,base,'/api/events?limit=1')['head_seq']==published+2
            finally:
                after.close()
    return dict(seed=seed, width=width, published=published, owner_granted=published+1,
                owner_revoked=published+2, diary_and_card_consistent=True, same_release=True,
                no_privacy_cache_after_restart=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('first',type=int)
    ap.add_argument('--shots',type=Path)
    args=ap.parse_args()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM'),headless=True,
                                   args=['--disable-dev-shm-usage'])
        for i,width in enumerate([390,768,1440]):
            print(json.dumps(sample(browser,args.first+i,width,args.shots)),flush=True)
        browser.close()
