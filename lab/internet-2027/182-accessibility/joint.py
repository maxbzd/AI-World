"""Temporary #98/#101 trajectory with real #102/#104 actions. No fixture code in Viewer."""
from pathlib import Path
import json
import os
import sys
import tempfile


from playwright.sync_api import sync_playwright

from accept import capture, check, menu, reading, settle, visible
from desktop import desktop
from followup import ADDRESS, TITLE, bind, button, forms_for, go_form, participant, response_confirm
from native import attach, source, publish, standalone
from route import BINARY, Session, Viewer, register


def case(bw, folder, seed, width, shots):
    with desktop(folder, BINARY) as a:
        wid = a.create(seed)
        a.api('/api/run', {'days':60})
        residents = a.api('/api/world')['residents']
        author, guest = [r['id'] for r in residents if r['age'] >= 18 and r['cash_uah'] >= 100][:2]
        init = a.snapshot()
    (folder / '.synthetic107').touch()
    site, _ = register(folder, wid, seed, author, TITLE)
    content = dict(title=TITLE, blocks=[dict(kind='text', text='Мастерская ищет помощников.'),
                                       dict(kind='contacts', resident_id=author)])
    with desktop(folder, BINARY) as a:
        s = Session(a, wid)
        ui = Viewer(bw, s, width, shots)
        pid = s.edit(author, None, 'create', site_id=site['id'], route='/start', content=content)['page_id']
        form = standalone(s, author, 'application', 0)
        issue = publish(ui, s, author, pid)
        check(not ui.errors, ui.errors)
    bind(folder, wid, seed, author, site, pid, 1)

    with desktop(folder, BINARY) as a:
        s = Session(a, wid)
        ui = Viewer(bw, s, width, shots)
        target = attach(ui, s, author, form, source(s.issue(site, pid, 1)), [form['page_id']])
        baseline = a.snapshot()
        check(baseline['balance_minor'] == init['balance_minor'] - 100)
        p = ui.tab()
        p.goto(ui.base+'/#/overview')
        visible(p, '#play-open')
        menu(p, 'settings')
        reading(p)
        menu(p, 'internet')
        visible(p, '[data-net=search]')
        p.locator('[data-net=visit][data-zone=directory]').press('Enter')
        visible(p, '[data-zone=results]')
        p.locator('[data-net=search]').fill(str(guest))
        p.locator('[data-zone=results]').first.press('Enter')
        visible(p, '.n98-title h1')
        check('Личные записи и переписка недоступны' in p.locator('body').inner_text())
        p.locator('[data-net=back]').press('Enter')
        visible(p, '[data-net=search]')
        check(p.locator('[data-net=search]').input_value() == str(guest))
        p.locator('[data-net=home]').press('Enter')
        visible(p, '[data-net=visit][data-zone=directory]')
        capture(p, shots, f'home-{width}')
        # No fabricated direct link: use the same existing R6 sections menu.
        menu(p, 'chats')
        settle(p)
        counts = [int(v.replace('\u00a0', '')) for v in p.locator('.thread .tcnt').all_text_contents()]
        largest = max(counts)
        p.locator('.thread').nth(counts.index(largest)).press('Enter')
        p.keyboard.press('Home')
        all_keys = p.locator('.msg').evaluate_all('els=>els.map(e=>e.dataset.rdkey)')
        check(len(set(all_keys)) == len(all_keys), 'duplicate message anchor')
        check(len(all_keys) == largest and largest > 1, counts)
        check(p.evaluate('document.activeElement.dataset.rdkey') == all_keys[0])
        p.keyboard.press('End')
        check(p.evaluate('document.activeElement.dataset.rdkey') == all_keys[-1])
        capture(p, shots, f'conversation-{width}')
        p.keyboard.press('Escape')
        check(p.locator('.thread.on:focus').count())
        menu(p, 'settings')
        visible(p, '#st-reading[aria-checked=true]')
        p.locator('[data-scale="150"]').press('Enter')
        menu(p, 'browser')
        addr = p.get_by_role('textbox', name='Адрес или название')
        addr.fill(ADDRESS)
        addr.press('Enter')
        p.get_by_text('Публичный выпуск 1', exact=True).wait_for()
        visible(p, 'button[data-b101=form]')
        capture(p, shots, f'site-{width}')
        route = []

        def watch(req):
            if req.url.endswith('/api/browser') and req.method == 'POST' and req.post_data_json['op'] == 'follow':
                route.append('follow')
            if '/api/forms?' in req.url and req.method == 'GET':
                check('x-form-actor' not in req.headers)
                route.append('card')
            if '/forms.html?' in req.url and req.is_navigation_request():
                route.append('page')
        p.on('request', watch)
        ms = go_form(p, wid, target, issue, 'Заявка')
        p.remove_listener('request', watch)
        check(route[0] == 'follow' and route.index('card') < route.index('page'), route)
        participant(p, guest)
        p.get_by_label('Роль').select_option('volunteer')
        button(p, 'Проверить условия')
        visible(p, 'dialog[open] #no:focus')
        p.keyboard.press('Escape')
        p.locator('dialog[open]').wait_for(state='detached')
        restored = p.evaluate("document.activeElement.textContent==='Проверить условия'")
        check(restored, 'cancel did not restore focus')
        check(a.snapshot() == baseline and not forms_for(s, guest), 'cancel mutated state')
        button(p, 'Проверить условия')
        visible(p, 'dialog[open]')
        check(p.evaluate('document.querySelector("dialog").scrollWidth<=document.querySelector("dialog").clientWidth'))
        capture(p, shots, f'review-{width}')
        seq = response_confirm(p, s, guest, 0)
        p.get_by_text(f'Записано · событие №{seq}', exact=False).wait_for()
        capture(p, shots, f'receipt-{width}')
        receipt, = forms_for(s, guest)
        check(receipt['submission_id'] == seq == baseline['head'] + 1)
        check(not ui.errors, ui.errors)
        p.close()
        after = a.snapshot()
        check(after['balance_minor'] == baseline['balance_minor'] and after['minute'] == baseline['minute'])
    with desktop(folder, BINARY) as a:
        s = Session(a, wid)
        check(after == a.snapshot() and forms_for(s, guest) == [receipt], 'lost receipt')
    print(json.dumps(dict(seed=seed, width=width, world_id=wid, founder=author, guest=guest,
                          published=issue, target=target, route=route, open_ms=ms,
                          longest=largest, threads=len(counts), cancel_focus=restored, submission=seq, before=baseline, after=after,
                          replay='replayed', reopen='equal')), flush=True)


if __name__ == '__main__':
    seed, width = map(int,sys.argv[1:3])
    shots = Path(sys.argv[3]) if len(sys.argv)>3 else None
    if shots:
        shots.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        bw = pw.chromium.launch(executable_path=os.environ['CHROMIUM'], args=['--no-sandbox'])
        case(bw, Path(tmp), seed, width, shots)
        bw.close()
