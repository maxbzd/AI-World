"""Real viewer in Chromium: offline fixtures, plus a temporary local game with --live-bin."""
import argparse
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

VIEWER = Path(__file__).resolve().parents[1] / 'viewer'
SIZES = [(390, 844), (1366, 768), (1920, 1080)]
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
        if day >= 2:  # A new idea now precedes the one being read.
            card = dict(INVITE, id=46, owner=1, invite=3, title='Обмен книгами')
            d['initiatives'].insert(0, dict(card=card, steps=[]))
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
    if who == 6:
        partial = dict(IDEA, id=50, owner=6, stage='stopped', attempts=5)
        unknown = dict(IDEA, id=51, title=None, owner=6, attempts=None, fee_uah=None,
                       users=None, updated=610560)
        d['initiatives'] = [
            dict(card=partial, steps=[None, STEPS[1], dict(at=13530, note='Изменили порядок остановок.')]),
            dict(card=unknown, steps=[]),
            dict(card=dict(INVITE, invite=6), steps=[dict(STEPS[0], note='Скрытая попытка')]),
            dict(card=IDEA, steps=[dict(STEPS[0], note='Чужая попытка')]),
        ]
    return d


def check_width(ideas):
    assert ideas.evaluate('''root => [root, ...root.querySelectorAll("*")].every(el =>
        !el.clientWidth || el.scrollWidth <= el.clientWidth + 1)''')


def check(browser, width, height, screenshots):
    page = browser.new_page(viewport=dict(width=width, height=height), reduced_motion='reduce',
                            timezone_id='America/Los_Angeles')
    page.set_default_timeout(5000)
    errors, requests, sockets, pending = [], [], [], []
    page.on('pageerror', lambda err: errors.append(str(err)))

    def console(msg):
        # Only the two deliberately failed HTTP requests below may report a Chromium error.
        if (msg.location.get('url', '').endswith('/api/resident/1')
                and msg.text.startswith('Failed to load resource:') and ('404' in msg.text or '503' in msg.text)):
            return
        if msg.type == 'error':
            errors.append(msg.text)

    page.on('console', console)
    page.route_web_socket('**/ws', lambda ws: sockets.append(ws))
    day, seed = 0, 42
    failures = []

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
            if who == 1 and failures:
                status = failures.pop(0)
                if status == 200:  # Wrong resident: do not show that person's record.
                    return route.fulfill(json=dossier(2, day))
                return route.fulfill(status=status, json=dict(error='Не удалось получить данные'))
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

    def advance(status=200):
        with page.expect_response('**/api/resident/1') as response:
            page.keyboard.press('Alt+1')
        assert response.value.status == status
        page.wait_for_function('!__aiw.state.run.active')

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
    check_width(ideas)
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
    check_width(ideas)
    drawer.get_by_role('tab', name='Портрет').click()
    page.get_by_role('button', name='Назад', exact=True).click()
    expect(drawer.locator('h2')).to_have_text(NAMES[0])
    expect(history).to_be_visible()
    expect(source).to_have_attribute('open', '')
    assert drawer.evaluate('el => el.scrollTop') == top
    expect(link).to_be_focused()
    advance()
    applications = first.locator('.idea-stats b').nth(1)
    expect(applications).to_have_text('13')
    with page.expect_response('**/api/resident/1') as stale:
        pending.pop().fulfill(json=dossier(1, 0))
    assert stale.value.json()['initiatives'][0]['card']['users'] == 12
    page.evaluate('() => new Promise(requestAnimationFrame)')
    expect(applications).to_have_text('13')
    expect(history).to_have_attribute('open', '')
    assert drawer.evaluate('el => el.scrollTop') == top
    # A newly inserted idea should not move the open journal or steal keyboard focus.
    toggle = history.locator('summary')
    toggle.focus()
    toggle.evaluate("el => el.scrollIntoView({block:'center'})")
    y = toggle.bounding_box()['y']
    advance()
    expect(applications).to_have_text('14')
    expect(ideas.locator('[data-keep="idea-46"]')).not_to_have_attribute('open', '')
    expect(toggle).to_be_focused()
    assert abs(toggle.bounding_box()['y'] - y) <= 1
    # The selected tab must remain visible even on a narrow, horizontally scrolling strip.
    last = drawer.get_by_role('tab', name='Хроника')
    last.press('Enter')
    expect(last).to_be_focused()
    expect(last).to_be_in_viewport(ratio=0.98)
    drawer.get_by_role('tab', name='Идеи').press('Enter')
    expect(history).to_have_attribute('open', '')
    assert abs(toggle.bounding_box()['y'] - y) <= 1
    # Distinguish a transient failure from a missing record and a mismatched response.
    failures.append(503)
    advance(503)
    expect(drawer.get_by_role('status')).to_contain_text('предыдущие данные')
    expect(page.locator('#dr-crumb')).to_contain_text('не обновлены')
    drawer.get_by_role('button', name='Повторить').click()
    expect(applications).to_have_text('15')
    expect(history).to_have_attribute('open', '')
    expect(drawer.get_by_role('status')).to_have_count(0)
    failures.extend([404, 200])
    advance(404)
    expect(ideas).to_have_count(0)
    expect(drawer.locator('.errbox')).to_contain_text('Житель не найден')
    expect(page.locator('#dr-crumb')).not_to_contain_text(NAMES[0])
    drawer.get_by_role('button', name='Повторить').click()
    expect(drawer.locator('.errbox')).to_contain_text('этого жителя')
    expect(drawer).not_to_contain_text(NAMES[1])
    drawer.get_by_role('button', name='Повторить').click()
    expect(applications).to_have_text('16')
    close()
    visit(6)
    partial = ideas.locator('[data-keep="idea-50"]')
    expect(partial).to_contain_text('Работа прекращена')
    expect(partial.locator('.idea-stats b')).to_have_text('—')
    partial.locator('.idea-trials summary').press('Space')
    expect(partial.locator('li')).to_have_count(2)
    expect(partial).to_contain_text('2 из 5')
    expect(partial).to_contain_text('Итог неизвестен')
    expect(partial).to_contain_text('Автор не указан')
    expect(partial).to_contain_text('Общие затраты неизвестны')
    unknown = ideas.locator('[data-keep="idea-51"]')
    expect(unknown).to_contain_text('Без названия')
    expect(unknown).to_contain_text('29 фев 2020 · 00:00')
    expect(unknown.locator('.idea-stats b')).to_have_text(['—', '—', '—'])
    expect(ideas).not_to_contain_text('Скрытая попытка')
    expect(ideas).not_to_contain_text('Чужая попытка')
    if screenshots and width == 390:
        drawer.evaluate('el => { el.scrollTop = 0; el.scrollTop = el.querySelector(".dr-tabs").offsetTop; }')
        page.mouse.move(0, 0)
        expect(page.locator('.toast')).to_have_count(0, timeout=9000)
        page.screenshot(path=screenshots / 'AI-World-partial-390.png')
    check_width(ideas)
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
    print(f'PASS {width}×{height}: people → ideas → source → coauthor → back → +1 day → Esc; '
          'focus, inserted idea, stale response, retry, 404, wrong id, empty, old, partial, new world')


def check_live(browser, binaries, screenshots):
    """Exercise the unmodified game API using only a new temporary MockMind world."""
    env = dict(os.environ, AIWORLD_MIND='mock')
    env.pop('AIWORLD_LLM_LOG', None)
    extension = '.exe' if os.name == 'nt' else ''
    with TemporaryDirectory(prefix='aiworld-dossier-') as tmp:
        db = str(Path(tmp) / 'world.db')
        subprocess.run([binaries / ('aiworld' + extension), 'new', '--db', db,
                        '--seed', '7101', '--residents', '16'], check=True, env=env, cwd=VIEWER.parent)
        with subprocess.Popen([binaries / ('aiworld-server' + extension), '--db', db, '--port', '0'],
                              stdout=subprocess.PIPE, text=True, env=env, cwd=VIEWER.parent) as server:
            try:
                base = server.stdout.readline().strip().split()[-1]
                assert base.startswith('http://127.0.0.1:')
                play_world(browser, base, screenshots)
            finally:
                server.terminate()


def play_world(browser, base, screenshots):
    page = browser.new_page(viewport=dict(width=1366, height=768), reduced_motion='reduce',
                            timezone_id='Asia/Tokyo')
    errors = []
    page.on('pageerror', lambda err: errors.append(str(err)))
    page.goto(base + '#/people')
    drawer = page.locator('#dr-body')
    page.locator('#pp-body tr.clickable').first.click()
    for name in ['Портрет', 'Мой ход', 'Наблюдение', 'Финансы', 'Связи', 'Жизнь', 'Хроника', 'Идеи']:
        tab = drawer.get_by_role('tab', name=name, exact=True)
        tab.click()
        expect(tab).to_have_attribute('aria-selected', 'true')
    expect(drawer.locator('.ideas')).to_contain_text('первые идеи')

    def advance(key, today):
        with page.expect_response('**/api/resident/*', timeout=60000) as response:
            page.keyboard.press(key)
        assert response.value.ok and response.value.json()['today'] == today
        page.wait_for_function('!__aiw.state.run.active')

    def close():
        page.keyboard.press('Escape')
        expect(page.locator('.drawer.open')).to_have_count(0)

    def open_person(who):
        with page.expect_response(base + 'api/resident/' + who) as response:
            page.locator(f'#pp-body [data-card="{who}"]').click()
        expect(drawer.locator('.ideas')).to_be_visible()
        return response.value.json()

    for month in range(2, 10):
        advance('Alt+3', f'2019-{month:02d}-01')
    close()
    page.get_by_role('button', name='Карточки', exact=True).click()
    ids = page.locator('#pp-body [data-card]').evaluate_all('els => els.map(el => el.dataset.card)')
    assert len(ids) >= 16
    published, checked = [], 0
    for who in ids:
        d = open_person(who)
        for item in d['initiatives']:
            card, steps = item['card'], item['steps']
            idea = drawer.locator(f'[data-keep="idea-{card["id"]}"]')
            expect(idea).to_have_count(1)
            expect(idea).to_contain_text(card['title'])
            expect(idea).to_contain_text(card['need'])
            expect(idea).to_contain_text(card['method'])
            if card['invite'] == d['id']:
                expect(idea.locator('.idea-trials')).to_have_count(0)
                continue
            extra = d['initiative_details'][str(card['id'])]
            assert extra['progress']['done'] <= extra['progress']['total']
            assert 0 <= extra['baseline']['adopted'] <= extra['baseline']['published'] <= 1
            expect(idea).to_contain_text('Этапы плана')
            expect(idea).to_contain_text('За 26 недель')
            if extra['origin']:
                expect(idea).to_contain_text(extra['origin']['check'])
            checked += 1
            expect(idea.locator('.idea-trials li')).to_have_count(len(steps))
            expect(idea.locator('.idea-trials b.neg')).to_have_count(sum(not s['passed'] for s in steps))
            for i, step in enumerate(steps):
                expect(idea.locator('.idea-trials li').nth(i)).to_contain_text(step['note'])
            cost = sum(s['cost_minor'] for s in steps)
            amount = f'{cost / 100:.2f}'.rstrip('0').rstrip('.').replace('.', ',')
            stats = idea.locator('.idea-stats b')
            assert ''.join(stats.first.text_content().split()) == amount + '₴'
            if card['partner'] and card['owner'] == d['id']:
                if idea.get_attribute('open') is None:
                    idea.locator(':scope > summary').click()
                partner = idea.locator(f'dl [data-r="{card["partner"]}"]')
                partner.click()
                expect(page).to_have_url(base + '#/people?r=' + str(card['partner']))
                expect(idea).to_contain_text('Соавтор')
                page.go_back()
                expect(page).to_have_url(base + '#/people?r=' + who)
                expect(partner).to_be_focused()
            if card['stage'] == 'published':
                expect(stats.nth(1)).to_have_text(str(card['users']))
                expect(stats.nth(2)).to_have_text(f"{card['fee_uah']} ₴" if card['fee_uah'] else 'Бесплатно')
                published.append((len(steps), who, card['id']))
        close()

    assert published, 'No publication to check in the simulated world'
    nsteps, who, number = max(published)
    open_person(who)
    idea = drawer.locator(f'[data-keep="idea-{number}"]')
    if idea.get_attribute('open') is None:
        idea.locator(':scope > summary').click()
    history = idea.locator('.idea-trials')
    history.locator('summary').click()
    page.mouse.move(0, 0)
    expect(page.locator('.toast')).to_have_count(0, timeout=9000)
    for width, height in SIZES:
        page.set_viewport_size(dict(width=width, height=height))
        drawer.evaluate('el => { el.scrollTop = 0; el.scrollTop = el.querySelector(".dr-tabs").offsetTop; }')
        check_width(drawer.locator('.ideas'))
        if screenshots:
            page.screenshot(path=screenshots / f'AI-World-live-{width}.png')
    top = drawer.evaluate('el => el.scrollTop')
    advance('Alt+1', '2019-09-02')
    expect(history).to_have_attribute('open', '')
    assert abs(drawer.evaluate('el => el.scrollTop') - top) <= 1
    close()
    assert not errors, errors
    page.close()
    print(f'PASS live: {len(ids)} residents, {checked} personal records, {len(published)} publications; '
          f'#{number}: {nsteps} attempts, +1 day, open history, scroll restored')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshots', type=Path)
    parser.add_argument('--chromium', type=Path)
    parser.add_argument('--live-bin', type=Path, help='Directory containing built aiworld and aiworld-server')
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.chromium)
        for size in SIZES:
            check(browser, *size, args.screenshots)
        if args.live_bin:
            check_live(browser, args.live_bin.resolve(), args.screenshots)
        browser.close()
