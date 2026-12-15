#!/usr/bin/env python3
"""AIWorld desktop route: rollback world is real, separate, unchanged, and can be opened."""
import argparse
import asyncio
import os
import socket
import subprocess
import tempfile
from pathlib import Path

from playwright.async_api import async_playwright, expect

ROOT = Path(__file__).resolve().parents[1]


async def test(pw, base, chromium):
    api = await pw.request.new_context(base_url=base, extra_http_headers={'X-AIWorld': '1'})
    for _ in range(150):
        try:
            if (await api.get('/app/api/ping')).ok:
                break
        except Exception:
            await asyncio.sleep(.2)
    else:
        raise RuntimeError('desktop did not start')
    made = await (await api.post('/app/api/worlds', data={
        'name': 'Репетиция', 'residents': 16, 'seed': 4301
    })).json()
    assert made['opened'], made
    wid = made['id']
    old = await (await api.get('/api/resident/2')).json()
    endpoint = '/api/god/editor'
    shot = await (await api.post(endpoint, data={'targets': [2]})).json()
    assert shot['world_id'] == wid
    invalid = dict(targets=[2], revision=shot['revision'], apply=True,
                   changes={'name': 'Новая запись'}, backup_id='missing-copy')
    assert (await api.post(endpoint, data=invalid)).status == 400
    assert old == await (await api.get('/api/resident/2')).json()
    browser = await pw.chromium.launch(executable_path=chromium, args=['--disable-dev-shm-usage'])
    p = await browser.new_page(reduced_motion='reduce')
    p.set_default_timeout(20000)
    await p.goto(base + '/#/people')
    await p.locator('#pp-body tr.clickable').first.wait_for()
    await p.locator('#god').click()
    await p.locator('[data-sel="2"]').check()
    await expect(p.locator('#gf-name')).to_have_value(old['name'])
    await p.locator('#gf-name').fill('Лада Самойлова')
    await p.locator('#gd-go').click()
    async with p.expect_response(
            lambda r: r.url == base + endpoint and r.request.post_data_json.get('apply') is True,
            timeout=60000) as pending:
        await p.locator('[data-confirm]').click()
    written = await pending.value
    assert written.status == 200, (written.status, await written.text())
    confirmation = await written.json()
    assert confirmation['ok'] and confirmation['targets'] == [2]
    await expect(p.locator('.gw-back')).to_have_count(0, timeout=20000)
    assert (await (await api.get('/api/resident/2')).json())['name'] == 'Лада Самойлова'
    listing = await (await api.get('/app/api/worlds')).json()
    copies = [w for w in listing['worlds'] if w['id'] != wid]
    assert len(copies) == 1 and copies[0]['name'].startswith('До правки'), listing
    assert confirmation['backup'] == copies[0]['id']
    await browser.close()
    for world, original in [(copies[0]['id'], True), (wid, False)]:
        assert (await api.post('/app/api/worlds/' + world + '/open', data={})).ok
        d = await (await api.get('/api/resident/2')).json()
        if original:
            assert d == old
        else:
            assert d['name'] == 'Лада Самойлова'
    print('Desktop: no copy rejected; one separate world created via UI; reopened copy == initial dossier; reopened source kept edit')
    await api.dispose()


async def main(exe, chromium):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    env = dict(os.environ, AIWORLD_NO_BROWSER='1', AIWORLD_HOME=str(ROOT), AIWORLD_MIND='mock')
    env.pop('AIWORLD_LLM_LOG', None)
    with tempfile.TemporaryDirectory(prefix='god43-app-') as data:
        with subprocess.Popen([exe, '--data', data, '--port', str(port), '--no-browser'], env=env, cwd=ROOT) as app:
            try:
                async with async_playwright() as pw:
                    await test(pw, f'http://127.0.0.1:{port}', chromium)
            finally:
                app.terminate()


if __name__ == '__main__':
    args = argparse.ArgumentParser()
    args.add_argument('--app', type=Path, required=True)
    args.add_argument('--chromium', default=os.environ.get('CHROMIUM'))
    opts = args.parse_args()
    asyncio.run(main(opts.app.resolve(), opts.chromium))
