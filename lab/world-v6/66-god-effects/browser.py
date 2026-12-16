"""Real local server and Chromium, synthetic world, no save or provider access.
Only the explicitly delayed response is intercepted; every body comes from the server.
"""
import argparse
import asyncio
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
from contextlib import contextmanager

from playwright.async_api import async_playwright, expect

ROOT = Path(__file__).resolve().parents[3]
EDIT = '/api/god/editor'
HISTORY = EDIT + '/history'
SECRET = 'В синей коробке билет'


@contextmanager
def server(binary, db, env):
    with subprocess.Popen([binary, '--db', db, '--port', '0'], cwd=ROOT, env=env,
                          stdout=subprocess.PIPE, text=True) as proc:
        try:
            url = proc.stdout.readline().strip().split()[-1].rstrip('/')
            assert url.startswith('http://127.0.0.1:')
            yield url
        finally:
            proc.terminate()


async def check(browser, base, width, screens, write):
    p = await browser.new_page(viewport={'width': width, 'height': 844}, reduced_motion='reduce')
    p.set_default_timeout(30000)
    errors = []
    p.on('pageerror', lambda err: errors.append(str(err)))
    await p.goto(base + '/#/people')
    q = p.locator
    await q('#pp-body tr.clickable, #pp-body .pcard').first.wait_for()

    async def post(endpoint, body, status=200):
        reply = await p.request.post(base + endpoint, data=body, timeout=90000)
        assert reply.status == status, (reply.status, await reply.text())
        return await reply.json()

    async def edit(ids, changes, status=200):
        rev = (await post(EDIT, {'targets': ids}))['revision']
        return await post(EDIT, {'targets': ids, 'revision': rev, 'changes': changes, 'apply': True}, status)

    async def opened(ids):
        await q('#god').click()
        for i in ids:
            await q(f'[data-sel="{i}"]').check()
        await q('#gf-name').wait_for()

    async def history(i=2):
        ids = [i]
        snap = await post(EDIT, {'targets': ids})
        return {'targets': ids, 'revision': snap['revision'], 'resident': i}

    async def capture(name):
        for area in ['.gh-dialog', '.gh-body']:
            assert await q(area).evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        if screens:
            await p.screenshot(path=str(screens / f'{name}-{width}.jpg'), quality=77)

    if write:
        await opened([2])
        await q('[data-gact=history]').click()
        await expect(q('.gh-body')).to_contain_text('пока нет')
        await p.keyboard.press('Escape')
        await q('#gf-find').fill('Общий навык')
        # One sub-ulp decimal correction cannot change the f32 input.
        before = float(await q('#gf-skill').input_value())
        await q('#gf-skill').fill(str(before + 1e-10))
        await expect(q('#gd-go')).to_be_disabled()
        await q('#gf-skill').fill('90')
        await q('#gd-go').click()
        await q('[data-confirm]').click()
        await expect(q('.gw-back')).to_have_count(0)
        req = await history()
        page = await post(HISTORY, req)
        seq = page['entries'][0]['seq']
        data = await post(HISTORY, {**req, 'seq': seq})
        assert data['turn'] is None and not data['actions']
        fields = {f['key']: f for f in data['fields']}
        assert fields['skill']['after'] == fields['effective']['after'] == 90
        await post(HISTORY, {**req, 'seq': 1}, 404)
        await post(HISTORY, {**req, 'resident': 1}, 400)
        await post(HISTORY, {**await history(1), 'seq': seq}, 404)
        await edit([2], {'skill': 90}, 400)
        await edit([1, 2], {'skill': 85, 'real': True}, 400)
        await opened([2])
        await q('#gf-name').fill('Черновик без записи')
        await q('[data-gact=history]').click()
        await q(f'[data-entry="{seq}"]').click()
        await expect(q('.gh-turn')).to_contain_text('Ждём следующего хода')
        await capture('pending')
        await expect(q('[data-effect=practice_ceiling]')).to_contain_text('40')
        await expect(q('[data-effect=practice_cases]')).to_contain_text('0')
        await q('[data-property=skill]').click()
        await expect(q('#gf-skill')).to_be_focused()
        await q('[data-section="Профиль"]').click()
        await expect(q('#gf-name')).to_have_value('Черновик без записи')
        await q('[data-gact=clear]').click()
        await p.keyboard.press('Escape')
        snap = await post(EDIT, {'targets': [2]})
        topic = next(f['value'] for f in snap['fields'] if f['key'] == 'field') or 'planning'
        print('fields for №2:', len(snap['fields']))
        await post('/api/resident/2/turn', {'choice': {'activity': 'practice', 'subject': topic}})
        await post(HISTORY, req, 409)
        await post('/api/run', {'days': 30})
        req = await history()
        data = await post(HISTORY, {**req, 'seq': seq})
        assert data['turn'] and data['last'] >= data['turn']['seq'] > seq
        print('next:', data['turn'], 'actions:', data['actions'])
        await edit([1, 2], {'skill': 84})
        await edit([1], {'portrait.memories': [SECRET]})
        feed = await p.request.get(base + '/api/events?after=0&limit=5000')
        assert feed.ok and SECRET not in await feed.text()
        assert SECRET not in str(await post(HISTORY, await history()))
    req = await history()
    page = await post(HISTORY, req)
    assert len(page['entries']) == 2, page
    group, single = [e['seq'] for e in page['entries']]
    result = await post(HISTORY, {**req, 'seq': single})
    assert result['turn'] is not None and not result['other_edits']
    await opened([2])
    await q('[data-gact=history]').click()
    await q(f'[data-entry="{single}"]').click()
    await expect(q('.gh-turn')).to_contain_text('Следующий ход')
    await capture('turn')
    assert await q('.gh-turn').evaluate('el=>el.getBoundingClientRect().top < innerHeight')
    await q('.gh-turn > details > summary').click()
    await expect(q('.gh-turn')).to_contain_text(f'№{result["turn"]["seq"]}')
    await expect(q('[data-property=effective] svg')).to_be_visible()
    await q('[data-property=effective]').click()
    await expect(q('#gf-effective')).to_be_focused()
    await expect(q('#gd-go')).to_be_disabled()
    await q('[data-sel="1"]').check()
    await expect(q('#gw-actions-title')).to_contain_text('Группа')
    await q('[data-gact=history]').click()
    await q('.gh-dialog select').select_option('2')
    await expect(q('.gh-list button')).to_have_count(2)
    # Delay A after the server has read its own snapshot. B must win.
    arrived, release, finished = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def intercept(route):
        body = route.request.post_data_json
        if body.get('seq') == group and body.get('resident') == 2 and not arrived.is_set():
            reply = await route.fetch()
            arrived.set()
            await release.wait()
            await route.fulfill(response=reply)
            finished.set()
        else:
            await route.continue_()

    await p.route('**' + HISTORY, intercept)
    await q(f'[data-entry="{group}"]').click()
    await asyncio.wait_for(arrived.wait(), 30)
    await q('.gh-dialog select').select_option('1')
    await expect(q('.gh-list button')).to_have_count(2)
    release.set()
    await asyncio.wait_for(finished.wait(), 30)
    await expect(q('.gh-list button')).to_have_count(2)
    await q(f'[data-entry="{group}"]').click()
    await expect(q('.gh-body')).to_contain_text('участников: 2')
    await expect(q('.gh-turn')).to_contain_text('другие вмешательства')
    await capture('group')
    await q('[data-back]').click()
    await expect(q(f'[data-entry="{group}"]')).to_be_focused()
    await p.keyboard.press('Escape')
    await expect(q('.gh-dialog')).to_have_count(0)
    await expect(q('.gw-back')).to_be_visible()
    await p.keyboard.press('Escape')
    assert not errors, errors
    assert (await history()) == req
    await p.close()
    print(f'PASS: {width}px, private history, sources, jump, group, delayed selection, read-only')


async def main(args):
    env = dict(os.environ, AIWORLD_MIND='mock', AIWORLD_IDENTITY='off')
    env.pop('AIWORLD_LLM_LOG', None)
    suffix = '.exe' if os.name == 'nt' else ''
    cli = args.bin / ('aiworld' + suffix)
    srv = args.bin / ('aiworld-server' + suffix)
    if args.screens:
        args.screens.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='god66-') as tmp:
        db = Path(tmp) / 'sample.db'
        subprocess.run([cli, 'new', '--db', db, '--seed', str(args.seed), '--residents', '16'],
                       cwd=ROOT, env=env, check=True)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(executable_path=args.chromium, args=['--disable-dev-shm-usage'])
            for width in [1366, 390]:
                with server(srv, db, env) as url:
                    await check(browser, url, width, args.screens, write=width == 1366)
            await browser.close()
            backups = list(Path(tmp).glob('before-edit-*.db'))
            assert len(backups) == 3, backups
            with server(srv, min(backups, key=lambda p: int(p.stem.rsplit('-', 1)[1])), env) as url:
                c = await pw.request.new_context()
                snap = await (await c.post(url + EDIT, data={'targets': [2]})).json()
                body = {'targets': [2], 'revision': snap['revision'], 'resident': 2}
                result = await (await c.post(url + HISTORY, data=body)).json()
                assert result['entries'] == []
                await c.dispose()
            with sqlite3.connect(db) as c:
                assert c.execute('pragma integrity_check').fetchone()[0] == 'ok'
                assert c.execute("select count(*) from events where kind='god'").fetchone()[0] == 3
            print('PASS: server restart, backup rollback, SQLite integrity, exactly 3 writes')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--bin', type=Path, required=True)
    parser.add_argument('--seed', type=int, default=4301)
    parser.add_argument('--chromium', default=os.environ.get('CHROMIUM'))
    parser.add_argument('--screens', type=Path)
    asyncio.run(main(parser.parse_args()))
