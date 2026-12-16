"""New user: long Cyrillic documents must remain editable, not get stuck on retry."""
from desktop import call, desktop
from journey import press, commit, enter, add
from playwright.sync_api import sync_playwright
import json
import os
import sys
import tempfile


def run(p, base, seed):
    init = call(p.request,base,'/app/api/worlds',dict(name='Редактура',residents=16,seed=seed))
    owner = next(r['id'] for r in call(p.request,base,'/api/world')['residents'] if r['age']>=18)
    def head():
        return call(p.request,base,"/api/events?limit=1")["head_seq"]
    initial=head()
    writes=[]
    def record(r):
        if r.request.method=='POST' and r.url==base+'/api/builder':
            writes.append(r.status)
    p.on("response",record)
    enter(p,base,owner)
    press(p,'Создать страницу')
    p.get_by_label('Заголовок страницы').fill('Программа')
    p.locator("textarea").fill("Материалы курса")
    for n in range(5):
        b=add(p,'document')
        b.locator('[name=title]').fill(f'Часть {n}')
        b.locator('textarea').fill('я'*7000)
    press(p,'Создать черновик')
    if p.locator('dialog').is_visible():
        press(p,'Подтвердить')
    p.locator("#notice.error").wait_for()
    print(json.dumps(dict(seed=seed,world=init["id"],writes=writes,
                          error=p.locator('#notice').inner_text(),
                          editable=p.locator('form').evaluate('f=>!f.inert')),ensure_ascii=False),flush=True)
    assert head()==initial
    assert p.locator("form").evaluate("f=>!f.inert") and not writes
    assert "32 КиБ" in p.locator('#notice').inner_text()
    assert all(len(s.input_value())==7000 for s in p.locator('[data-kind=document] textarea').all())
    for s in p.locator('[data-kind=document] textarea').all():
        s.fill("я"*500)
    commit(p,'Создать черновик')
    assert writes==[200] and head()==initial+1
    assert all(len(s.input_value())==500 for s in p.locator('[data-kind=document] textarea').all())


with tempfile.TemporaryDirectory() as data, sync_playwright() as pw, desktop(data) as base:
    browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM'),headless=True)
    p=browser.new_page(viewport={"width":390,"height":850},reduced_motion='reduce')
    p.set_default_timeout(8000)
    run(p,base,int(sys.argv[1]))
    browser.close()
