"""No native forms provider: an ordinary published release still works."""
import json
import os
import sys
import tempfile
from playwright.sync_api import sync_playwright
from desktop import call, desktop
from journey import commit, enter, press

seed=int(sys.argv[1])
with tempfile.TemporaryDirectory(prefix='builder102-no-forms-') as profile, desktop(profile) as base, sync_playwright() as pw:
    bw=pw.chromium.launch(executable_path=os.getenv('CHROMIUM'),headless=True)
    p=bw.new_page(viewport={'width':390, 'height':850})
    world=call(p.request,base,'/app/api/worlds',dict(name='Пленэр',residents=16,seed=seed))['id']
    owner=next(r['id'] for r in call(p.request,base,'/api/world')['residents'] if r['age']>=18)
    enter(p,base,owner)
    press(p,'Создать страницу')
    p.get_by_label('Заголовок страницы').fill('Первый пленэр')
    p.locator('textarea').fill('Этюд набережной.')
    commit(p,'Создать черновик')
    commit(p,'Опубликовать')
    with p.expect_response(lambda r:r.url.endswith('/api/forms/attachment-options')) as later:
        commit(p,'Показывать владельца и контакты')
    assert later.value.status==404
    p.locator('.attachment').wait_for(state='hidden')
    assert not p.get_by_label('Существующая форма').count()
    path=p.get_by_role('link',name='Смотреть выпуск 1').get_attribute('href')
    p.goto(base+path)
    p.get_by_text('Этюд набережной.',exact=True).wait_for()
    assert call(p.request,base,'/api/events?limit=1')['head_seq']==20
    bw.close()
print(json.dumps(dict(seed=seed,width=390,provider=404,link_still_reads=True,attachment_hidden=True,head=20)))
