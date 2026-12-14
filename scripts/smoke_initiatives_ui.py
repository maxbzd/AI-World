"""Offline Chromium smoke test: real viewer, synthetic HTTP and WebSocket data only."""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

VIEWER = Path(__file__).resolve().parents[1] / 'viewer'
NAMES = ['Марта Коваль', 'Богдан Лис', 'София Гай', 'Вадим Кравец', 'Дарья Левчук',
         'Артём Панченко', 'Вера Левко', 'Глеб Мороз', 'Яна Петренко', 'Денис Садовый',
         'Алина Чумак', 'Антон Литвин', 'Ольга Билан', 'Тимур Климов', 'Ирина Дуб']
PEOPLE = [dict(id=i, name=name, age=25 + i, sex='f' if i % 2 else 'm', city='kyiv',
               net_worth_uah=92000 - i * 3400, profession=['engineer', 'artist_designer',
               'software_developer', 'teacher', 'journalist'][i % 5], body=dict(mood=84 - i))
          for i, name in enumerate(NAMES, 1)]
IDEA = dict(id=42, owner=1, partner=2, invite=None, title='Доставка в один рейс',
            need='Три мастерские отправляют заказы в один квартал разными машинами.',
            method='Собрать заказы до полудня и построить общий маршрут на вечер.',
            field='logistics', track='venture', parent=7, stage='published', created=7200,
            updated=15000, attempts=4, users=12, fee_uah=40, owner_work=True, partner_work=True)
STEPS = [dict(at=9210 + 1440 * i, who=1 + i % 2, passed=i != 1, cost_minor=8025, note=note)
         for i, note in enumerate(['Сверили адреса и собрали первый маршрут.',
                                   'Вечером машина опоздала к закрытию мастерской.',
                                   'Перенесли погрузку на час раньше.',
                                   'Успели развезти все заказы до закрытия.'])]
INVITE = dict(IDEA, id=45, owner=3, invite=1, partner=None, stage='draft', track='civic',
              title='Обмен инструментами', need='Соседи покупают дрель ради одного ремонта.',
              method='Составить список инструментов, которыми можно поделиться.',
              created=16440, updated=16440, attempts=0, users=0, fee_uah=0, parent=11,
              owner_work=False, partner_work=False)
SOURCE = dict(IDEA, id=7, owner=3, partner=None, title='Карта заявок по кварталам',
              need='Как снизить пробег курьера?', method='Сравнить длину маршрутов.',
              track='research', parent=None, fee_uah=0, partner_work=False, created=0, updated=6360)
LONG = 'Проверка' * 20 + '<b>текст & «кавычки»</b>'


def dossier(who, day):
    r = PEOPLE[who - 1]
    d = dict(r, born='1993-01-01', residence=dict(city_id='kyiv'), work=r, finance=r,
             social={}, personal=dict(skills=[dict(id='logistics', name='Логистика')]))
    if who == 4:  # Old server.
        return d
    d.update(initiatives=[], initiative_shelf=[], initiative_sources=[])
    if who in (1, 2):
        d['initiatives'] = [dict(card=dict(IDEA, users=12 + day), steps=STEPS)]
    if who == 1:
        d['initiatives'].append(dict(card=INVITE, steps=[]))
        d['initiative_sources'] = [7, 5]
        d['initiative_shelf'] = [INVITE, SOURCE, dict(SOURCE, id=8, title='Город на слух', track='art')]
    if who == 2:
        # Long unbroken words, missing participant and literal markup in all free text.
        card = dict(IDEA, id=44, title='<em>идея</em>', need=LONG, method=LONG, owner=2,
                    partner=981, stage='testing', attempts=1, parent=888, users=0, fee_uah=0)
        d['initiatives'].insert(0, dict(card=card, steps=[dict(STEPS[0], who=981, note=LONG)]))
    if who == 5:  # Partial response: never borrow private steps or non-public cards.
        d.update(initiatives=None, initiative_sources=[123], initiative_shelf=[
            dict(SOURCE, steps=[dict(STEPS[0], note='Чужая запись')]), INVITE])
    return d


def check(browser, width, height, screenshots):
    page = browser.new_page(viewport=dict(width=width, height=height), reduced_motion='reduce',
                            timezone_id='America/Los_Angeles')
    page.set_default_timeout(5000)
    errors, requests, sockets, pending = [], [], [], []
    page.on('pageerror', lambda err: errors.append(str(err)))
    page.on('console', lambda msg: errors.append(msg.text) if msg.type == 'error' else None)
    page.route_web_socket('**/ws', lambda ws: sockets.append(ws))
    day, seed = 0, 42

    def world():
        return dict(date=f'2019-01-{15 + day}', seed=seed, residents=PEOPLE, businesses=[])

    def respond(route):
        nonlocal day
        path = urlsplit(route.request.url).path
        if path == '/' or path.startswith('/app/'):
            file = (VIEWER / (path.lstrip('/') or 'index.html')).resolve()
            assert VIEWER in file.parents and file.suffix in ('.html', '.js', '.css')
            return route.fulfill(path=file)
        if path == '/menu/hb.js':
            return route.fulfill(body='', content_type='application/javascript')
        if path.startswith('/api/resident/'):
            who = int(path.split('/')[-1])
            requests.append(who)
            if who == 1 and requests.count(1) == 2:
                pending.append(route)  # Delay the refresh on Back until after the day changes.
                return
            if seed != 42:
                return route.fulfill(json=dict(dossier(3, day), id=who, name=NAMES[who - 1]))
            return route.fulfill(json=dossier(who, day))
        if path == '/api/run':
            assert route.request.post_data_json == {'days': 1}
            day += 1
            sockets[0].send(json.dumps(dict(type='state', world=world())))
            return route.fulfill(json=dict(to=world()['date']))
        payloads = {'/api/world': world(), '/api/events': dict(events=[]), '/api/photos': {},
                    '/api/news': dict(items=[]), '/api/exchange': dict(companies=[])}
        return route.fulfill(json=payloads[path])

    page.route('**/*', respond)
    page.goto('http://aiworld.test/#/people')
    drawer = page.locator('#dr-body')
    ideas = drawer.locator('.ideas')
    first = ideas.locator('[data-keep="idea-42"]')
    history = first.locator('.idea-trials')

    def visit(who):
        page.locator('#pp-body').get_by_text(NAMES[who - 1], exact=True).click()
        expect(drawer.locator('h2')).to_have_text(NAMES[who - 1])
        drawer.get_by_role('tab', name='Идеи').click()
        expect(ideas).to_be_visible()

    def close():
        page.keyboard.press('Escape')
        expect(page.locator('.drawer.open')).to_have_count(0)
        expect(page).to_have_url('http://aiworld.test/#/people')

    def fits():
        assert ideas.evaluate('''root => [root, ...root.querySelectorAll("*")].every(el =>
            !el.clientWidth || el.scrollWidth <= el.clientWidth + 1)''')

    visit(1)
    expect(first).to_have_attribute('open', '')
    expect(first).to_contain_text(IDEA['need'])
    expect(first).to_contain_text(IDEA['method'])
    expect(first).to_contain_text('Соавтор')
    expect(first).to_contain_text('321 ₴')
    expect(first).to_contain_text('40 ₴')
    expect(first).to_contain_text('6 янв 2019 · 00:00')
    if width == 390:
        history.locator('summary').press('Enter')
    else:
        history.locator('summary').click()
    expect(history.locator('li')).to_have_count(4)
    expect(history.locator('li').nth(1)).to_contain_text('Неудача')
    expect(history.locator('li').nth(1)).to_contain_text('80,25 ₴')
    expect(history.locator('li').first).to_contain_text('7 янв 2019 · 09:30')
    drawer.evaluate('el => { el.scrollTop = 0; el.scrollTop = el.querySelector(".dr-tabs").offsetTop; }')
    fits()
    if screenshots and width != 1920:
        page.screenshot(path=screenshots / f'AI-World-dossier-{width}.png')
    invitation = ideas.locator('[data-keep="idea-45"]')
    expect(invitation).to_have_count(1)  # No duplicate from shelf.
    invitation.locator('summary').click()
    expect(invitation).to_contain_text('ждём ответа')
    expect(invitation).not_to_contain_text('Соавтор')
    expect(invitation).to_contain_text('№11')
    expect(ideas).to_contain_text('№5')
    first.locator('[data-source="7"]').click()
    source = ideas.locator('[data-keep="idea-7"]')
    expect(source).to_have_attribute('open', '')
    expect(source).to_contain_text('Бесплатно')
    expect(source).to_contain_text('1 янв 2019 · 00:00')
    expect(source).to_contain_text('не подтверждает научное открытие')
    expect(source.locator('.idea-trials')).to_have_count(0)
    if screenshots and width == 1920:
        history.locator('summary').click()
        drawer.evaluate('el => { el.scrollTop = 0; el.scrollTop = el.querySelector(".dr-tabs").offsetTop; }')
        page.mouse.move(0, 0)
        page.screenshot(path=screenshots / f'AI-World-dossier-{width}.png')
        history.locator('summary').click()
    assert requests == [1], requests
    link = history.locator('[data-r="2"]').last
    link.evaluate("el => el.scrollIntoView({block:'center'})")
    top = drawer.evaluate('el => el.scrollTop')
    assert top > 0
    link.click()
    expect(drawer.locator('h2')).to_have_text(NAMES[1])
    expect(page).to_have_url('http://aiworld.test/#/people?r=2')
    second = ideas.locator('[data-keep="idea-44"]')
    second.locator('.idea-trials summary').click()
    expect(second).to_contain_text('№981')
    expect(second).to_contain_text('№888')
    expect(second.locator('[data-r="981"], em, b b, dd b, li p b')).to_have_count(0)
    expect(second).to_contain_text(LONG)
    expect(first).to_contain_text('№7')
    expect(first).not_to_contain_text(SOURCE['title'])
    fits()
    drawer.get_by_role('tab', name='Портрет').click()
    page.get_by_role('button', name='Назад', exact=True).click()
    expect(drawer.locator('h2')).to_have_text(NAMES[0])
    expect(history).to_be_visible()
    expect(source).to_have_attribute('open', '')
    assert drawer.evaluate('el => el.scrollTop') == top
    page.keyboard.press('Alt+1')
    applications = first.locator('.idea-stats b').nth(1)
    expect(applications).to_have_text('13')
    with page.expect_response('**/api/resident/1') as stale:
        pending.pop().fulfill(json=dossier(1, 0))
    assert stale.value.json()['initiatives'][0]['card']['users'] == 12
    page.evaluate('() => new Promise(requestAnimationFrame)')
    expect(applications).to_have_text('13')
    expect(history).to_have_attribute('open', '')
    assert drawer.evaluate('el => el.scrollTop') == top
    close()
    visit(3)
    expect(ideas).to_contain_text('первые идеи')
    expect(ideas.locator('.idea')).to_have_count(0)
    close()
    visit(4)
    expect(ideas).to_contain_text('Сервер не передал')
    drawer.get_by_role('tab', name='Портрет').click()
    expect(drawer.get_by_text('Биография', exact=True)).to_be_visible()
    close()
    visit(5)
    expect(ideas).to_contain_text('№123')
    expect(ideas).not_to_contain_text('Чужая запись')
    expect(ideas).not_to_contain_text(INVITE['title'])
    seed = 43  # A new world can start on the same date and reuse the same resident id.
    sockets[0].send(json.dumps(dict(type='state', world=world())))
    expect(ideas).to_contain_text('первые идеи')
    expect(ideas).not_to_contain_text('№123')
    close()
    assert not errors, errors
    page.close()
    print(f'PASS {width}×{height}: people → ideas → source → coauthor → back → +1 day → Esc; stale response, empty, old, partial, new world')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshots', type=Path)
    parser.add_argument('--chromium', type=Path)
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.chromium)
        for size in [(390, 844), (1366, 768), (1920, 1080)]:
            check(browser, *size, args.screenshots)
        browser.close()
