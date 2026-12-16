"""Adversarial browser checks. All synthetic HTTP substitutions live here only."""
import json
from pathlib import Path
import tempfile
import time

from playwright.sync_api import sync_playwright

from desktop import api, client, desktop, free_port, snapshot, spawn, WIDTHS
from journey import UI


def run(ui,seed):
    p,call,base = ui.p,ui.call,ui.base
    created=call('/app/api/worlds',dict(name='Пустая',residents=8,seed=seed))
    p.goto(base+'/#/browser')
    ui.screen('home')
    assert 'пока нет' in ui.panel.inner_text()
    assert not ui.panel.locator('article').count()
    ui.ready('saved','saved')
    assert not ui.field('visit').count()
    p.goto('about:blank')
    w=spawn(call,seed)
    wid=w['world_id']
    other=call('/app/api/worlds/'+wid+'/duplicate',dict(name=f'Парк {seed}',reseed=False))['id']
    assert created['id']!=wid and wid!=other
    before=snapshot(call)
    endpoint=base+'/api/browser'
    headers={'x-aiworld-world':wid}
    assert ui.ctx.request.get(endpoint).status==409
    assert ui.ctx.request.get(endpoint,headers={'x-aiworld-world':other}).status==409
    assert ui.ctx.request.post(endpoint,headers=headers,data={'invalid':'x'*9000}).status==413
    raw=ui.ctx.request.get(endpoint,headers=headers).json()
    assert raw['world_id']==wid and set(raw)=={'world_id','format','seed','posts','names','resolution','now_minute'}
    assert all(set(x)=={'id','name','visibility'} for x in raw['names'])
    assert all(set(x)=={'id','author','version','topic','text','date','created_minute','visibility'}
               for x in raw['posts'])
    post=raw['posts'][0]
    path='/post/'+str(post['id'])
    p.goto(base+'/#/browser')
    ui.screen('home')
    ui.url(path)
    ui.screen('post')
    ui.ready('star','post')
    key='aiw.browser101.v1:'+wid+':'+str(seed)+':0'
    read=lambda:p.evaluate('k=>localStorage.getItem(k)',key)
    previous=read()
    assert post['text'] not in previous
    external=['https://example.invalid','http://circle.sim','//outside.invalid','file:///tmp/file',
              'data:text/html,hi','javascript:void(0)','circle.sim:80','club.sim/../world']
    for value in external:
        ui.url(value)
        ui.screen('post')
        ui.panel.get_by_text('Внешние сайты',exact=False).wait_for()
        assert ui.field('address').input_value()==path and ui.tabs()==1
        assert p.url==base+'/#/browser'
    assert not ui.writes and not ui.errors
    ui.url('circle.sim')
    ui.screen('post')
    assert 'не подключён' in ui.panel.inner_text()
    assert ui.writes==['browser']
    assert read()==previous

    p.route(endpoint,lambda r:r.fulfill(status=503,body='offline'))
    ui.field('new').click()
    ui.field('retry').wait_for()
    assert post['text'] not in ui.panel.inner_text() and read()==previous
    p.unroute(endpoint)
    ui.ready('retry','home')
    assert ui.tabs()==2
    ui.field('close').nth(1).press('Enter')
    ui.screen('post')
    current=read()
    # Force a non-cooperative transport in this denial-only case. Real abort
    # closes the route; this response is deliberately delivered even later.
    p.evaluate("""payload => {
      const request = window.fetch;
      window.fetch = (path, init) => {
        if (path !== '/api/browser') return request(path, init);
        window.fetch = request;
        return new Promise(resolve => window.deliver101 = () => resolve(Response.json(payload)));
      };
    }""",{**raw,'world_id':other})
    ui.field('new').click()
    ui.field('cancel').wait_for()
    p.wait_for_function('typeof deliver101==="function"')
    p.keyboard.press('Escape')
    ui.field('resume').wait_for()
    assert current==read()
    ui.ready('resume','post')
    p.evaluate('deliver101()')
    p.wait_for_timeout(100)
    ui.screen('post')
    assert ui.tabs()==1 and current==read()

    # Revoke a formerly visible source, then attempt a direct open and a bookmark.
    secret='НЕ ПОКАЗЫВАТЬ'
    private={**post,'visibility':'group','text':secret,'topic':secret}
    changed={**raw,'posts':[private,*raw['posts'][1:]]}
    p.route(endpoint,lambda r:r.fulfill(json=changed))
    ui.ready('reload-tab','unavailable')
    ui.ready('saved','saved')
    assert secret not in ui.panel.inner_text() and post['text'] not in ui.panel.inner_text()
    ui.ready('visit','unavailable')
    assert not ui.panel.locator('p[dir]').count()
    p.unroute(endpoint)
    text='<strong>только текст</strong> https://example.invalid\\n'+'Я'*32000
    long={**raw,'posts':[{**post,'text':text,'topic':'Ё'*380}]}
    p.route(endpoint,lambda r:r.fulfill(json=long))
    ui.ready('reload-tab','post')
    assert ui.panel.locator('p[dir]').text_content()==text
    assert not ui.panel.locator('p[dir] *').count()
    assert text not in read()
    p.unroute(endpoint)

    p.route(endpoint,lambda r:r.fulfill(json={**raw,'world_id':other}))
    ui.field('reload-tab').click()
    ui.field('reload').wait_for()
    assert not ui.field('address').count() and post['text'] not in ui.panel.inner_text()
    p.unroute(endpoint)
    p.reload()
    ui.screen('post')
    p.evaluate("k=>localStorage.setItem(k,'{bad')",key)
    ui.ready('new','home')
    assert 'правки не записаны' in ui.panel.inner_text()
    p.reload()
    ui.screen('home')
    assert 'повреждены' in ui.panel.inner_text() and read()=='{bad'
    p.evaluate("([k,v])=>localStorage.setItem(k,v)",[key,current])
    p.reload()
    ui.screen('post')
    p.evaluate("() => { Storage.prototype.setItem=()=>{throw new Error('quota')}; }")
    ui.ready('new','home')
    assert 'сохранение недоступно' in ui.panel.inner_text()
    p.reload()
    ui.screen('post')
    assert read()==current and snapshot(call)==before

    # A real change from a second client: do not combine the old R6 buffer
    # with a new host even when ids of residents, posts and the seed all match.
    call('/app/api/worlds/'+other+'/open',{})
    started=time.perf_counter()
    ui.field('reload').wait_for()
    stale_ms=round((time.perf_counter()-started)*1000,1)
    assert not ui.field('address').count() and not ui.panel.locator('p[dir]').count()
    ui.field('reload').click()
    ui.screen('home')
    assert ui.tabs()==1 and '0' in ui.field('saved').inner_text()
    assert snapshot(call)==before and read()==current
    assert ui.writes==['browser'] and not ui.errors,(ui.writes,ui.errors)
    return dict(width=ui.width,seed=seed,world_id=wid,clone=other,external_rejected=len(external),
                stale_ms=stale_ms,long_length=len(text),old_profile_preserved=True,stale_dropped=True,kept_journal=before['journal'])


if __name__=='__main__':
    with sync_playwright() as pw:
        for i,width in enumerate(WIDTHS):
            with tempfile.TemporaryDirectory() as d, desktop(Path(d)/'world',free_port()) as base:
                ctx=client(pw,Path(d)/'profile',width)
                ui=UI(ctx,base,width)
                try:
                    print(json.dumps(run(ui,101201+i)),flush=True)
                except Exception:
                    ui.info()
                    raise
                finally:
                    ctx.close()
