"""Actual local R6 UI. Only transport cancellation/503 is injected; never successful output."""
from pathlib import Path
import json
import os
import re
import sys
import tempfile
import time

from playwright.sync_api import sync_playwright, expect, Error
from scenario import desktop

expect.set_options(timeout=12000)


def walk(pw, binary, output, source, seed, width):
    with tempfile.TemporaryDirectory() as tmp, desktop(binary,Path(tmp)/'world') as app:
        wid,_=app.create(seed)
        snapshot=app.api('/api/search',wid=wid)
        assert snapshot['source']==source
        before=app.ledger()[0]
        clone=app.api('/app/api/worlds/'+wid+'/duplicate', dict(name='Тот же мир',reseed=False))['id']
        assert clone!=wid
        ctx=pw.chromium.launch_persistent_context(Path(tmp)/'profile',
          executable_path=os.environ.get('CHROMIUM'),headless=True,reduced_motion='reduce',
          locale='ru-RU',viewport=dict(width=width,height=900),args=['--disable-dev-shm-usage'])
        p=ctx.pages[0]
        p.set_default_timeout(12000)
        errors=[]
        calls=[]
        def watch(req):
            if req.url.startswith('http') and not req.url.startswith(app.base+'/'):
                errors.append('external request')
            if req.url.startswith(app.base+'/api/search'):
                assert req.method=='GET' and '?' not in req.url
                calls.append(req.url.rsplit('/',1)[-1])
            if req.url.startswith(app.base+'/api/') and req.method!='GET':
                errors.append(req.url)
        p.on('request',watch)
        p.on('pageerror',lambda e:errors.append(str(e)))
        el=p.locator
        words=el('#s109-q')
        status=el('.s109 [data-label]')
        top=el('.s109 [data-open]').first
        form=el('.s109 form')
        def shot(label):
            p.evaluate('document.fonts.ready')
            assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
            assert el('.s109').evaluate('el=>el.scrollWidth<=el.clientWidth+1 && el.clientWidth<=innerWidth')
            p.screenshot(path=output/f'{width}-{label}.jpg',quality=82,animations='disabled')
        def nav():
            el('#play-open').click()
            el('#nav [data-nav=search]').press('Enter')
            expect(status).to_contain_text('Что ищем')
        def submit(value):
            words.fill(value)
            words.press('Enter')
        def enter(selector):
            el('.s109 '+selector).first.press('Enter')
        try:
            p.goto(app.base+'/#/social')
            el('.sx-post').first.wait_for()
            nav()
            # A real name/title from the generated world, not a canned source.
            candidate=next(d for d in snapshot['documents'] if len(d['title'])>=3)
            query=candidate['title']
            start=time.perf_counter()
            submit(query)
            top.wait_for()
            first_ms=round((time.perf_counter()-start)*1000,1)
            assert 1<=el('.s109 [data-open]').count()<=5
            expect(el('.s109 article').first).to_contain_text(re.compile('Все слова|Фраза целиком'))
            shot('results')
            for engine in ['bing','duck','google']:
                el('.s109 input[value="'+engine+'"]').check()
                top.wait_for()
                assert el('.s109 input[name=strategy]:checked').input_value()==engine
            el('.s109 [name=topic]').select_option(query)
            top.wait_for()
            enter('[data-by]')
            top.wait_for()
            expect(el('.s109 [data-remove]')).to_be_visible()
            enter('[data-remove]')
            top.wait_for()
            first=el('.s109 article').first
            chosen=int(re.search(r'запись №(\d+)',first.inner_text()).group(1))
            doc=next(d for d in snapshot['documents'] if d['target']['id']==chosen)
            top.press('Enter')
            expect(el('.s109 [data-back]')).to_be_focused()
            assert el('.s109 article p').text_content()==doc['text']
            expect(el('.s109 article')).to_contain_text('событие №'+str(doc['source_seq']))
            shot('record')
            p.keyboard.press('Escape')
            expect(top).to_be_focused()
            # A negative path and public typo correction on a real generated word.
            absent='небывалыйдирижабль'
            submit(absent)
            expect(status).to_contain_text('Ничего не найдено')
            assert not el('.s109 article').count()
            assert absent not in p.url and absent not in p.evaluate('JSON.stringify(localStorage)')
            enter('[data-reset]')
            expect(status).to_contain_text('Ничего не найдено')
            word=next(w for d in snapshot['documents'] for w in re.findall('[а-яёіїєґ]{6,}', d['text'].lower()))
            typo=word[:2]+'щ'+word[2:]
            submit(typo)
            expect(status).to_contain_text('Исправление')
            assert word.replace('ё','е') in status.inner_text()
            # Fail, then recover via a real GET. Deliberately hold the obsolete request
            # past the next response. The cancelled version must never repaint.
            endpoint=app.base+'/api/search'
            p.route(endpoint,lambda r:r.fulfill(status=503,body='unavailable'),times=1)
            submit(query)
            expect(status).to_contain_text('Не удалось')
            assert not el('.s109 article').count()
            enter('[data-again]')
            top.wait_for()
            held=[]
            p.route(endpoint,lambda r:held.append(r),times=1)
            submit(absent)
            expect(status).to_contain_text('Проверяем')
            for _ in range(40):
                if held: break
                p.wait_for_timeout(50)
            assert len(held)==1
            enter('[data-stop]')
            expect(status).to_contain_text('отменён')
            submit(query)
            top.wait_for()
            try:
                held[0].continue_()
            except Error as exc:
                assert 'cancel' in str(exc).lower() or 'closed' in str(exc).lower()
            p.wait_for_timeout(180)
            top.wait_for()
            if source=='index108':
                again=int(re.search(r'запись №(\d+)',el('.s109 article').first.inner_text()).group(1))
                target=next(d for d in snapshot['documents'] if d['target']['id']==again)
                top.press('Enter')
                enter('[data-browser]')
                el('.b101[data-screen=post]').wait_for()
                assert el('[data-b101=address]').input_value()=='/post/'+str(again)
                assert el('.b101 p[dir]').text_content()==target['text']
                p.screenshot(path=output/f'{width}-browser.jpg',quality=82,animations='disabled')
                nav()
                submit(query)
                top.wait_for()
            else:
                top.press('Enter')
                assert not el('[data-browser]').count()
                enter('[data-back]')
                top.wait_for()
            assert app.ledger()[0]==before
            assert calls.count('search')>=12 and 'scope' in calls
            app.open(clone)
            expect(el('.s109 article')).to_have_count(0)
            expect(status).to_contain_text(re.compile('сменился|обновился|проверить|приостановлен'))
            assert not errors,errors
            return dict(width=width,seed=seed,source=source,world_id=wid,first_ms=first_ms,
                        query=query,typo=typo,corrected=word,opened=doc['target'],
                        source_seq=doc['source_seq'],catalog_calls=calls.count('search'),scope_calls=calls.count('scope'),
                        unchanged=before['journal'],errors=errors,browser=source=='index108',
                        empty=True,keyboard=True,cancel=True,retry=True,external_switch=True)
        except Exception:
            print(p.url,errors, p.locator('body').inner_text()[:1100],file=sys.stderr)
            raise
        finally:
            ctx.close()


if __name__=='__main__':
    binary,folder,source,*pairs=sys.argv[1:]
    out=Path(folder)
    out.mkdir(parents=True,exist_ok=True)
    assert pairs and source in ('index108','r6')
    with sync_playwright() as pw:
        for pair in pairs:
            seed,width=map(int,pair.split(':'))
            print(json.dumps(walk(pw,binary,out,source,seed,width),ensure_ascii=False),flush=True)
