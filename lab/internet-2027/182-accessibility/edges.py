"""Real no-message world and long conversation; explicitly synthetic fault injection."""
from pathlib import Path
import json
import os
import sys
import tempfile

from playwright.sync_api import sync_playwright

from accept import SIZES, capture, check, menu, messages, metrics, reading, settle, tab, visible
from desktop import desktop


def repaint(p):
    p.evaluate("""async()=>{
      const {bus} = await import('/app/core/store.js');
      const before = document.querySelector('.chat-body');
      bus.emit('social');
      await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
      if(before.isConnected) throw Error('no re-render');
    }""")


def opened(bw, a, scale=100):
    p, errors = tab(bw, a, 390, 844, reduced=False)
    p.goto(a.origin+'/#/settings')
    reading(p, scale)
    p.locator('#st-motion').press('Enter')
    check(p.locator('body.no-motion').count())
    menu(p, 'chats')
    return p, errors


def reject(bw, a, shots):
    before = a.snapshot()
    p, errors = opened(bw, a)
    p.get_by_text('В истории пока нет переписок', exact=True).wait_for()
    check(not p.locator('.msg').count())
    visible(p, '.chat-pane [role=status]')
    capture(p, shots, 'empty')
    # No fake history. Delay and fail one real history read, then retry the live server.
    menu(p, 'settings')
    with p.expect_response('**/api/events?after=0&limit=3000'):
        p.reload()
    held = []
    p.route('**/api/events?after=0&limit=1', lambda r: held.append(r), times=1)
    menu(p, 'chats')
    visible(p, '.rd-discreet[role=status]')
    check(held, 'no request')
    held[0].fulfill(status=503, body='{}', content_type='application/json')
    visible(p, '.rd-warning[role=status]')
    capture(p, shots, 'unavailable')
    p.locator('.rd-warning [data-retry-history]').press('Enter')
    p.get_by_text('В истории пока нет переписок', exact=True).wait_for()
    check(not p.locator('.rd-warning,.msg').count())
    p.close()
    check(not errors, errors)
    # Write failure and a hostile stored preference, not a real user profile.
    p, errors = tab(bw, a, 390, 844)
    p.add_init_script("""localStorage.setItem('aiw.reading182','{"active":1,"scale":"1999"}');
      const set=Storage.prototype.setItem;
      Storage.prototype.setItem=function(k,v){
        if(k==='aiw.reading182') throw new DOMException('test','QuotaExceededError');
        return set.call(this,k,v)
      }""")
    p.goto(a.origin+'/#/settings')
    reading(p, 125)
    visible(p, '#pr-local[role=status]')
    p.reload()
    visible(p, '#st-reading[aria-checked=false]')
    p.close()
    check(not errors and a.snapshot() == before, errors)
    print('PASS empty, loading, 503, retry, denied storage and invalid stored value', flush=True)


def delayed(bw, a, shots):
    p, errors = opened(bw, a)
    settle(p)
    buttons = p.locator('.chat-head [data-r]')
    first, second = buttons.evaluate_all('els=>els.map(b=>({id:b.dataset.r,name:b.textContent}))')
    held = []
    p.route('**/api/resident/'+first['id'], lambda r: held.append(r), times=1)
    with p.expect_request('**/api/resident/'+first['id']):
        buttons.first.press('Enter')
    visible(p, '.drawer.open .skel')
    p.evaluate("id=>location.hash='#/chats?r='+id", second['id'])
    visible(p, '.drawer.open .dr-tabs')
    with p.expect_response('**/api/resident/'+first['id']):
        held[0].continue_()
    repaint(p)
    check(p.locator('#dr-crumb').inner_text() == 'Досье · '+second['name'])
    check(p.locator('.rh-main h2').inner_text() == second['name'])
    p.keyboard.press('Escape')
    p.locator('.drawer.open').wait_for(state='detached')
    check(p.evaluate('document.activeElement.dataset.r') == first['id'], 'lost after redraw')
    check(not p.locator('#app[inert]').count())
    p.locator('.thread.on').press('Enter')
    p.keyboard.press('Home')
    keys = p.locator('.msg').evaluate_all("els=>els.map(n=>n.dataset.rdkey)")
    check(len(set(keys)) == len(keys), keys)
    if len(keys) > 1:
        p.keyboard.press('ArrowDown')
        repaint(p)
        check(p.evaluate('document.activeElement.dataset.rdkey') == keys[1], keys)
    p.keyboard.press('Escape')
    visible(p, '.read-choosing .thread.on:focus')
    p.keyboard.press('End')
    check(p.locator('.thread').last.evaluate('n=>n===document.activeElement'))
    p.keyboard.press('Enter')
    visible(p, '.chat-body:focus')
    p.locator('#read-list').press('Space')
    p.keyboard.press('Escape')
    visible(p, '.chat-body:focus')
    p.locator('#ch-q').fill('НетТакогоИмени')
    p.get_by_text('Нет совпадений', exact=True).wait_for()
    check(p.locator('#ch-q:focus').count())
    p.locator('.rd-found [data-ch-reset]').press('Enter')
    settle(p)
    check(p.locator('#ch-q:focus').count())
    p.close()
    check(not errors, errors)
    print('PASS delayed old resident, logical restore, message keys, compact list, search', flush=True)


def zoom(bw, a, shots):
    p, errors = opened(bw, a, 200)
    settle(p)
    results = []
    for w, h in SIZES:
        p.set_viewport_size(dict(width=w, height=h))
        settle(p)
        row = metrics(p)
        check(row['font'] == 30 and row['width'] >= 280 and row['height'] >= 150, row)
        check(not any(row[k] for k in ('message','layout','spill','bar','dock','motion')), row)
        results.append([w, row['width'], row['height']])
        if w == 390:
            capture(p, shots, 'large')
    menu(p, 'social')
    visible(p, '.sx-text')
    check(p.locator('.sx-text').first.evaluate('e=>parseFloat(getComputedStyle(e).fontSize)>=32'))
    menu(p, 'chats')
    settle(p)
    p.set_viewport_size(dict(width=390, height=844))
    # Synthetic API stress only. Escape and wrap unbroken text, never create HTML.
    text = 'Тест' * 32 + '<i data-test182>строка</i>'
    def long_name(route):
        original = route.fetch(max_redirects=0)
        data = original.json()
        for r in data['residents']:
            r['name'] = text + str(r['id'])
        route.fulfill(response=original, json=data)
    p.route('**/api/world', long_name)
    p.reload()
    settle(p)
    visible(p, '.chat-head [data-r]')
    check(text in p.locator('.chat-head').inner_text())
    check(not p.locator('[data-test182]').count())
    row = metrics(p)
    check(row['font'] == 30 and not row['message'] and not row['spill'] and not row['layout'], row)
    check(p.locator('.chat-head').evaluate('e=>e.clientWidth===e.scrollWidth'), 'long name overflow')
    p.locator('.chat-head [data-r]').last.focus()
    check(p.locator('.chat-head').evaluate('e=>e.scrollTop>0'), 'second participant unreachable')
    p.close()
    check(not errors, errors)
    print('PASS 200% widths and long escaped token:', results, flush=True)


def journey(bw, folder, seed, shots):
    with desktop(folder, os.environ['BASE']) as a:
        check(a.api('/app/api/worlds', dict(name='Пусто',residents=0,seed=seed,studio=False), expected=400) == 400)
        a.create(seed)
        reject(bw, a, shots)
        a.api('/api/run', {'days':14})
        count = messages(a)
        print(json.dumps(dict(seed=seed, day14=a.snapshot(), effects=count)), flush=True)
        if count == 0:
            # Real negative after a fortnight, independent of the empty day-zero test.
            p, errors = opened(bw, a)
            p.get_by_text('В истории пока нет переписок', exact=True).wait_for()
            check(not p.locator('.msg,.thread,.rd-warning').count() and not errors, errors)
            p.close()
            a.api('/api/run', {'days':46})
            check(messages(a)>0)
        before = a.snapshot()
        delayed(bw, a, shots)
        check(a.snapshot() == before, 'interactions mutated state')
        a.api('/api/run', {'days':76 if count else 30})
        before = a.snapshot()
        zoom(bw, a, shots)
        check(a.snapshot() == before, 'zoom mutated state')
        print(json.dumps(before))


if __name__ == '__main__':
    shots = Path(sys.argv[2]) if len(sys.argv)>2 else None
    if shots:
        shots.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as t, sync_playwright() as pw:
        bw = pw.chromium.launch(executable_path=os.environ['CHROMIUM'], args=['--no-sandbox'])
        journey(bw, Path(t), int(sys.argv[1]), shots)
        bw.close()
