"""Browser UI race/failure controls only. The transport here is synthetic, not R6 acceptance."""
import asyncio, json, os
from pathlib import Path
from playwright.async_api import async_playwright
root=Path(__file__).resolve().parents[3]/'app/ui'
async def run():
 async with async_playwright() as pw:
    browser=await pw.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),headless=True,args=['--disable-gpu'])
    ctx=await browser.new_context();page=await ctx.new_page();requests=[];release=asyncio.Event();started=asyncio.Event(); fail_once=True;delayed=False; voice_allowed=True
    async def route(rt):
        nonlocal fail_once
        url=rt.request.url
        if url.startswith('http://localhost:11700/menu/'):
            path=root/url.split('/menu/')[-1].split('?')[0];return await rt.fulfill(body=path.read_bytes(),content_type={'.js':'application/javascript','.css':'text/css','.html':'text/html'}[path.suffix])
        if url.endswith('/heartbeat'):return await rt.fulfill(json={'ok':True})
        r=rt.request.post_data_json;requests.append(r)
        if r['type']=='status':return await rt.fulfill(json={'enabled':True,'world_id':'a'*32,'revision':17,'now_minute':90})
        if r['type']=='act':
            if fail_once:
                fail_once=False;return await rt.abort('failed')
            return await rt.fulfill(json={'accepted':True,'repeated':True,'event_id':18,'revision':18})
        if delayed and r['actor']==2:
            started.set();await release.wait()
        msg='POV '+str(r['actor']);messages=[{'id':11,'from':3,'body':{'text':msg},'opened':False}]
        if voice_allowed:messages.append({'id':12,'from':3,'body':{'voice':{'pcm_u8':[128]*80}},'opened':True})
        return await rt.fulfill(json={'revision':17,'now_minute':90,'view':{'enrolled':True,'receipts':True,'contacts':[],'groups':[],'invitations':[],'messages':messages}})
    await page.route('**/*',route)
    await page.goto('http://localhost:11700/menu/messenger117.html?world=demo')
    await page.get_by_text('POV 1',exact=True).wait_for()
    delayed=True
    await page.locator('#actor').fill('2');await page.locator('#actor').press('Tab');await asyncio.wait_for(started.wait(),2)
    assert not await page.get_by_text('POV 1',exact=True).count()
    await page.locator('#actor').fill('3');await page.locator('#actor').press('Tab');await page.get_by_text('POV 3',exact=True).wait_for()
    release.set();await asyncio.sleep(.1);assert not await page.get_by_text('POV 2',exact=True).count()
    # Neither an ordinary refresh nor choosing a new resident sends a message.
    await page.locator('#refresh').click();await page.get_by_text('POV 3',exact=True).wait_for()
    assert not [r for r in requests if r['type']=='act']
    voice_allowed=False
    await page.get_by_role('button',name='Воспроизвести заметку').click()
    await page.get_by_text('Заметка больше не доступна.',exact=True).wait_for()
    assert not await page.get_by_role('button',name='Воспроизвести заметку').count()
    await page.get_by_role('button',name='Отметить прочитанным').click();await page.get_by_role('button',name='Повторить ту же команду').wait_for()
    assert await page.locator('#refresh').is_disabled()
    await page.get_by_role('button',name='Повторить ту же команду').click()
    await page.get_by_text('Принято · событие №18 (повтор без нового действия)',exact=True).wait_for()
    acts=[r['request'] for r in requests if r['type']=='act'];assert len(acts)==2 and acts[0]==acts[1]
    await browser.close();print(json.dumps({'transport':'synthetic','browser':'chromium','stale_response_discarded':True,'read_only_refresh':True,'uncertain_write_retries_same_id':True,'distinct_writes':1,'revoked_voice_not_played':True}))
asyncio.run(run())

