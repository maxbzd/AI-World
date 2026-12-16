"""Owner regression: two desktop copies with the SAME event number and different edits."""
import argparse
import asyncio
import os
from pathlib import Path
import socket
import subprocess
import tempfile

from playwright.async_api import async_playwright, expect

ROOT = Path(__file__).resolve().parents[3]
EDIT = '/api/god/editor'
HISTORY = EDIT + '/history'


async def exercise(pw, url, chromium):
    api = await pw.request.new_context(base_url=url, extra_http_headers={'X-AIWorld': '1'})
    for _ in range(150):
        try:
            if (await api.get('/app/api/ping')).ok:
                break
        except Exception:
            pass
        await asyncio.sleep(.2)
    else:
        raise RuntimeError('Desktop did not start')

    async def post(endpoint, data, status=200):
        r = await api.post(endpoint, data=data, timeout=60000)
        assert r.status == status, (endpoint, r.status, await r.text())
        return await r.json() if status == 200 else None

    async def journal(world):
        snap = await post(EDIT, {'targets': [1]})
        assert snap['world_id'] == world
        query = {'resident': 1, 'targets': [1], 'revision': snap['revision']}
        entries = (await post(HISTORY, query))['entries']
        return entries, query

    async def check(world, value, stale=None):
        entries, query = await journal(world)
        assert len(entries) == 1, entries
        query['seq'] = entries[0]['seq']
        if stale:
            assert stale['seq'] == query['seq']
            await post(HISTORY, stale, 409)
        result = await post(HISTORY, query)
        skill = next(f for f in result['fields'] if f['key'] == 'skill')
        assert skill['after'] == value and result['turn'] is None
        return query

    async def write(world, value):
        entries, _ = await journal(world)
        assert not entries
        p = await browser.new_page(reduced_motion='reduce')
        p.set_default_timeout(45000)
        q = p.locator
        await p.goto(url + '/#/people')
        await q('#pp-body tr.clickable, #pp-body .pcard').first.wait_for()
        await q('#god').click()
        await q('[data-sel="1"]').check()
        await q('#gf-find').fill('Общий навык')
        await q('#gf-skill').fill(str(value))
        await q('#gd-go').click()
        async with p.expect_response(
                lambda r: r.url == url + EDIT and r.request.post_data_json.get('apply') is True,
                timeout=60000) as pending:
            await q('[data-confirm]').click()
        response = await pending.value
        assert response.ok, await response.text()
        copy = (await response.json())['backup']
        assert copy and copy != world
        await expect(q('.gw-back')).to_have_count(0, timeout=30000)
        await q('#god').click()
        await q('[data-sel="1"]').check()
        await q('[data-gact=history]').click()
        await q('[data-entry]').click()
        await expect(q('[data-effect=skill] dd').nth(1)).to_have_text(str(value))
        await expect(q('.gh-turn')).to_contain_text('Ждём следующего хода')
        await p.close()
        return copy

    settings = await (await api.get('/app/api/settings')).json()
    assert settings['mode'] == 'mock' and not settings['paid_ok'] and not settings['check_updates']
    made = await post('/app/api/worlds', {'name': 'Две копии', 'residents': 16, 'seed': 66029})
    assert made['opened']
    a = made['id']
    browser = await pw.chromium.launch(executable_path=chromium, args=['--disable-dev-shm-usage'])
    b = await write(a, 91)
    first = await check(a, 91)
    assert (await api.post(f'/app/api/worlds/{b}/open', data={})).ok
    c = await write(b, 93)
    second = await check(b, 93, first)
    assert (await api.post(f'/app/api/worlds/{a}/open', data={})).ok
    await check(a, 91, second)
    assert (await api.post(f'/app/api/worlds/{c}/open', data={})).ok
    entries, _ = await journal(c)
    assert not entries
    print('PASS: desktop, same seq', first['seq'], 'values 91/93, stale 409 twice, rollback clean')
    await browser.close()
    await api.dispose()


async def main(args):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    env = dict(os.environ, AIWORLD_NO_BROWSER='1', AIWORLD_HOME=str(ROOT),
               AIWORLD_MIND='mock', AIWORLD_IDENTITY='off')
    env.pop('AIWORLD_LLM_LOG', None)
    with tempfile.TemporaryDirectory(prefix='god66-desktop-') as tmp:
        (Path(tmp) / 'settings.json').write_text('{"mode":"mock","check_updates":false}', encoding='utf-8')
        cmd = [args.app.resolve(), '--data', tmp, '--port', str(port), '--no-browser']
        with subprocess.Popen(cmd, cwd=ROOT, env=env) as app:
            try:
                async with async_playwright() as pw:
                    await exercise(pw, f'http://127.0.0.1:{port}', args.chromium)
            finally:
                app.terminate()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--app', type=Path, required=True)
    parser.add_argument('--chromium', default=os.environ.get('CHROMIUM'))
    asyncio.run(main(parser.parse_args()))
