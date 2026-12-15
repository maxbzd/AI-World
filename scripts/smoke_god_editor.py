#!/usr/bin/env python3
"""R6 №43: real viewer + API, only short-lived synthetic saves. Delay and 503 are injected."""
import argparse
import asyncio
import sqlite3
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from playwright.async_api import async_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
ENDPOINT = '/api/god/editor'


async def case(browser, base, width, screens):
    p = await browser.new_page(viewport={'width': width, 'height': 844}, reduced_motion='reduce')
    p.set_default_timeout(20000)
    errors = []
    p.on('pageerror', lambda err: (print('browser error:',err), errors.append(str(err))))
    await p.goto(base + '/#/people')
    await p.locator('#pp-body tr.clickable, #pp-body .pcard').first.wait_for()
    api = p.request
    l = p.locator

    async def post(payload, code=200):
        response = await api.post(base + ENDPOINT, data=payload)
        assert response.status == code, (response.status, await response.text())
        return await response.json()

    async def resident(i):
        return await (await api.get(base + '/api/resident/' + str(i))).json()

    salary_written = asyncio.Event()
    release_salary = asyncio.Event()

    async def confirm(*, double=False):
        # A closed modal alone does not prove a successful commit. Check the
        # matching write response first, then the post-write world refresh.
        def is_write(reply):
            req = reply.request
            return (reply.url == base + ENDPOINT and req.method == 'POST'
                    and req.post_data_json.get('apply') is True)

        await l('[data-confirm]').wait_for()
        started = time.monotonic()
        async with p.expect_response(is_write, timeout=60000) as pending:
            if double:
                await l('[data-confirm]').evaluate('el=>{el.click();el.click()}')
            else:
                await l('[data-confirm]').click()
                await asyncio.wait_for(salary_written.wait(), timeout=20)
                try:
                    await expect(l('[data-confirm]')).to_be_disabled()
                    await expect(l('[data-cancel]')).to_be_disabled()
                    await p.keyboard.press('Escape')
                    await expect(l('.gw-review')).to_be_visible()
                    assert (await resident(2))['work']['wage_uah'] == 43210.15
                    # Only this reply is held; the write itself has completed.
                    await asyncio.sleep(5.25)
                finally:
                    release_salary.set()
        reply = await pending.value
        assert reply.status == 200, (reply.status, await reply.text())
        body = await reply.json()
        assert body['ok'] and body['backup'] and body['targets'] == [2]
        saved = time.monotonic()
        await expect(l('.gw-back')).to_have_count(0, timeout=20000)
        print(f'Confirmed {width}: HTTP {saved-started:.3f}s, UI {time.monotonic()-saved:.3f}s')

    d = await resident(2)
    no_job = d['work']['profession'] in ('unemployed', None, '')
    data = await post({'targets': [2]})
    fields = {f['key']: f for f in data['fields']}
    for key, value in [('city', d['residence']['city_id']), ('wage', d['work']['wage_uah']),
                       ('health', d['body']['health']), ('openness', d['traits']['openness']),
                       ('followers', d['social']['followers']), ('name', d['name'])]:
        assert fields[key]['value'] == value, (key, fields[key]['value'], value)

    # In-flight A is fulfilled after selecting only B, editing B and changing sections.
    hold = asyncio.Event()
    first = asyncio.Event()
    done = asyncio.Event()
    delay = width == 1366
    failed = False
    writes = []

    async def intercept(route):
        nonlocal failed
        payload = route.request.post_data_json
        if payload.get('apply'):
            writes.append(payload)
        if payload.get('apply') and 'wage' in payload.get('changes', {}):
            result = await route.fetch()
            salary_written.set()
            await release_salary.wait()
            await route.fulfill(response=result)
        elif delay and payload == {'targets': [1]} and not first.is_set():
            result = await route.fetch()
            first.set()
            await hold.wait()
            await route.fulfill(response=result)
            done.set()
        elif delay and payload == {'targets': [3]} and not failed:
            failed = True
            await route.fulfill(status=503, json={'error': 'Тест отказа снимка'})
        else:
            await route.continue_()

    await p.route('**' + ENDPOINT, intercept)
    await l('#god').click()
    await expect(l('#gd-go')).to_be_disabled()
    if delay:
        await l('[data-sel="1"]').check()
        await asyncio.wait_for(first.wait(), 10)
        await expect(l('#gd-go')).to_be_disabled()
        await l('[data-sel="1"]').uncheck()
    await l('[data-sel="2"]').check()
    await expect(l('#gf-name')).to_have_value(d['name'])
    await l('[data-section="Работа"]').click()
    await expect(l('#gf-wage')).to_have_value(str(d['work']['wage_uah']).removesuffix('.0'))
    assert await l('.gw-back').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
    assert await l('.gd-ops').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
    if screens:
        await p.screenshot(path=str(screens / f'after-{width}.jpg'), quality=60)
    await l('#gf-wage').fill('43210.15')
    await l('[data-section="Профиль"]').click()
    if delay:
        hold.set()
        await asyncio.wait_for(done.wait(), 10)
    await expect(l('#gf-name')).to_have_value(d['name'])
    await l('#gf-find').fill('оклад')
    await expect(l('#gf-wage')).to_have_value('43210.15')
    if no_job:
        assert fields['schedule']['value'] is None
        await l('#gd-go').click()
        await expect(l('#gw-status')).to_contain_text('профессию')
        await expect(l('.gw-review')).to_have_count(0)
        await l('#gf-find').fill('Профессия')
        await l('#gf-profession').fill('Пекарь')
    await l('#gd-go').click()
    await expect(l('.gw-review')).to_contain_text('43210.15')
    await p.keyboard.press('Escape')
    await expect(l('.gw-review')).to_have_count(0)
    await l('[data-gact=clear]').click()
    await expect(l('#gd-go')).to_be_disabled()
    assert await resident(2) == d and writes == []
    if not no_job:
        await l('#gf-find').fill('Профессия')
        await l('#gf-profession').fill('')
        await l('#gd-go').click()
        await expect(l('.gw-review-warning')).to_contain_text('Прекращение договора')
        if d['work']['wage_uah'] != 0:
            await expect(l('.gw-review-ops')).to_contain_text('Оклад')
        await expect(l('.gw-review-ops')).not_to_contain_text('Договор, сфера и график сохраняются')
        if screens and width == 1366:
            await p.screenshot(path=str(screens / 'contract-review.jpg'), quality=60)
        await l('[data-cancel]').click()
        await l('[data-gact=clear]').click()
        assert await resident(2) == d
    await l('#gf-find').fill('Подписчики')
    await l('#gf-followers').fill('')
    await expect(l('#gd-go')).to_be_disabled()
    await l('[data-gact=clear]').click()
    await l('[data-sel="1"]').check()
    await l('#gf-find').fill('имя')
    await expect(l('#gf-name')).to_have_attribute('placeholder', 'У всех по-разному')
    if screens and width == 1366:
        await p.screenshot(path=str(screens / 'group.jpg'), quality=60)
    await l('[data-gact=selnone]').click()
    if delay:
        await l('[data-sel="3"]').check()
        await expect(l('#gf-content')).to_contain_text('недоступно')
        await expect(l('#gd-go')).to_be_disabled()
        await l('[data-gact=retry]').click()
        await expect(l('#gf-name')).to_have_value((await resident(3))['name'])
    await p.keyboard.press('Escape')
    await expect(l('.gw-back')).to_have_count(0)
    # Real dossier entry, origin focus, then reopen the top level selector.
    row = l('#pp-body tr.clickable, #pp-body .pcard').first
    await row.click()
    await l('#dr-body [data-act=god]').click()
    await l('#gf-name').wait_for()
    chosen = int(await l('.gw-target input:checked').get_attribute('data-sel'))
    await expect(l('#gf-name')).to_have_value((await resident(chosen))['name'])
    await p.keyboard.press('Escape')
    await p.keyboard.press('Escape')
    await l('#god').click()
    await l('#gd-q').fill('2')
    await l('[data-sel="2"]').focus()
    await p.keyboard.press('Space')
    await expect(l('#gf-name')).to_have_value(d['name'])
    if width == 1920 and not no_job:
        # Change exactly one field through the UI. The following edit (name)
        # must read this updated salary and leave it alone.
        await l('[data-section="Работа"]').click()
        await l('#gf-wage').fill('43210.15')
        await l('#gd-go').click()
        await l('[data-confirm]').wait_for()
        await expect(l('.gw-review-warning')).to_have_count(0)
        await confirm()
        assert len(writes) == 1 and writes[0]['changes'] == {'wage': 43210.15}
        writes.clear()
        updated = await resident(2)
        assert updated['work'] == {**d['work'], 'wage_uah': 43210.15}
        d = updated
        await l('#god').click()
        await l('[data-sel="2"]').check()
        await l('[data-section="Работа"]').click()
        await expect(l('#gf-wage')).to_have_value('43210.15')
        await l('[data-section="Профиль"]').click()
    new_name = 'Лада ' + str(width)
    await l('#gf-name').fill(new_name)
    await l('#gd-go').click()
    await l('[data-confirm]').wait_for()
    if delay:
        # A real intervening transaction invalidates an open confirmation.
        await post({'targets': [2], 'revision': data['revision'], 'changes': {'followers': 17}, 'apply': True})
        await l('[data-confirm]').click()
        await expect(l('[data-gact=retry]')).to_be_visible()
        await expect(l('#gd-go')).to_be_disabled()
        assert (await resident(2))['name'] == d['name']
        await l('[data-gact=retry]').click()
        await expect(l('#gf-name')).to_have_value(new_name)
        await l('#gd-go').click()
        await l('[data-confirm]').wait_for()
    await confirm(double=True)
    assert len(writes) == (2 if delay else 1), writes
    assert writes[-1]['changes'] == {'name': new_name}
    after = await resident(2)
    assert after['name'] == new_name and after['work'] == d['work']
    await post(writes[-1], 409)
    if delay:
        # A real advance must invalidate a pre-run revision, also while the queue is busy.
        initial = await post({'targets': [2]})
        advancing = asyncio.create_task(api.post(base + '/api/run', data={'days': 30}))
        conflict = False
        for _ in range(30):
            if advancing.done():
                break
            probe = await api.post(base + ENDPOINT, data={'targets': [2]})
            if probe.status == 409:
                conflict = True
                break
        completed = await advancing
        assert completed.ok, await completed.text()
        await post({'targets': [2], 'changes': {'name': 'Старый запрос'},
                    'revision': initial['revision'], 'apply': True}, 409)
        assert (await resident(2))['name'] == new_name
        print('30-day step, request during calculation returned 409:', conflict)
    assert not errors, errors
    print(f'Chromium {width}: both entries, current fields, group, keyboard, cancellation, one write per edit, duplicate 409; delayed/error/conflict={delay}')
    await p.close()
    return no_job


async def run(args):
    env = dict(os.environ, AIWORLD_MIND='mock')
    env.pop('AIWORLD_LLM_LOG', None)
    suffix = '.exe' if os.name == 'nt' else ''
    if args.screens:
        args.screens.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='god-43-') as tmp:
        src = Path(tmp) / 'source.db'
        subprocess.run([args.old_bin / ('aiworld' + suffix), 'new', '--db', src, '--seed', str(args.seed),
                        '--residents', '16'], cwd=ROOT, env=env, check=True)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(executable_path=args.chromium, args=['--disable-dev-shm-usage'])
            for width in [1366, 390, 1920]:
                db = Path(tmp) / f'world-{width}.db'
                shutil.copy2(src, db)
                with subprocess.Popen([args.bin / ('aiworld-server' + suffix), '--db', db, '--port', '0'],
                                      stdout=subprocess.PIPE, text=True, cwd=ROOT, env=env) as server:
                    try:
                        base = server.stdout.readline().strip().split()[-1].rstrip('/')
                        assert base.startswith('http://127.0.0.1:')
                        no_job = await case(browser, base, width, args.screens)
                    finally:
                        server.terminate()
                backups = list(Path(tmp).glob('before-edit-*.db'))
                assert len(backups) == {1366: 2, 390: 3, 1920: 4 + int(not no_job)}[width]
                for backup in backups:
                    with sqlite3.connect(backup) as conn:
                        assert conn.execute('pragma integrity_check').fetchone()[0] == 'ok'
                        assert not conn.execute("select 1 from events where payload like '%Лада %'").fetchone()
                for copy in [db, min(backups, key=lambda f: f.stat().st_mtime_ns)]:
                    with subprocess.Popen([args.bin / ('aiworld-server' + suffix), '--db', copy, '--port', '0'],
                                          stdout=subprocess.PIPE, text=True, cwd=ROOT, env=env) as server:
                        try:
                            base = server.stdout.readline().strip().split()[-1].rstrip('/')
                            assert base.startswith('http://127.0.0.1:')
                            c = await pw.request.new_context()
                            who = await (await c.get(base + '/api/resident/2')).json()
                            assert (who['name'] == 'Лада ' + str(width)) == (copy == db)
                            await c.dispose()
                        finally:
                            server.terminate()
            await browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--bin', required=True, type=Path)
    parser.add_argument('--old-bin', type=Path)
    parser.add_argument('--seed', type=int, default=4301)
    parser.add_argument('--chromium', default=os.environ.get('CHROMIUM'))
    parser.add_argument('--screens', type=Path)
    args = parser.parse_args()
    args.old_bin = args.old_bin or args.bin
    asyncio.run(run(args))
