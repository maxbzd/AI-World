"""Real AIWorld UI, no fake responses. The lost-ack test drops one actual reply."""
from desktop import launch
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
import json
import os
import sys
import tempfile


def run(h, page, width, seed, folder):
    wid=h.make(seed)
    errors=[]
    page.on('pageerror', lambda err: errors.append(str(err)))
    page.set_default_timeout(9000)
    page.goto(h.url+'/menu/#worlds', wait_until='domcontentloaded')
    start=page.locator('[data-id="'+wid+'"] [data-a=creative]')
    expect(start).to_be_visible()
    start.focus()
    page.keyboard.press('Enter')
    page.wait_for_url('**/menu/creative.html*')
    label=lambda name: page.get_by_label(name,exact=True)
    button=lambda name: page.get_by_role('button',name=name,exact=True)
    click=lambda name: button(name).click()
    status=page.locator('#status')
    def shot(name):
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.screenshot(path=folder/f'{width}-{name}.jpg',type='jpeg',quality=84,full_page=True)
    def enter(i):
        label('Житель').select_option(index=i)
        click('Режим Бога')
        click('Войти')
        expect(button('К наблюдению')).to_be_visible()
    def leave():
        click('К наблюдению')
        expect(button('Режим Бога')).to_be_visible()
    def saved():
        expect(status).to_contain_text('Готово · событие')
    def draw(title, row):
        click('Новый рисунок')
        label('Название рисунка').fill(title)
        cells=page.locator('#fields .art136 button')
        cells.nth(0).focus()
        page.keyboard.press('Space')
        page.keyboard.press('ArrowRight')
        expect(cells.nth(1)).to_be_focused()
        page.keyboard.press('Space')
        for ink, indexes in row:
            click(ink)
            for index in indexes:
                cells.nth(index).click()
        if width==390 and title=='Закат':
            shot('paint')
        click('Сохранить рисунок')
        saved()
    def create(title, partner=False):
        click('Новая доска')
        label('Название кейса').fill(title)
        if partner:
            label('Соавтор').select_option(index=1)
        label('Принимать игровые приглашения').check()
        click('Создать доску')
        saved()
    def publish():
        click('Опубликовать')
        click('Выпустить')
        saved()
    expect(page.locator('#work')).to_contain_text('Пока нет открытых работ')
    if width==390: shot('empty')
    before=h.api('/api/events')['head_seq']
    roster=h.api('/app/api/creative',dict(world_id=wid,op={'kind':'read'}))['people']
    a,b,c,d=[x['id'] for x in roster[:4]]
    enter(0)
    click('Canva')
    click('Новый рисунок')
    label('Название рисунка').fill('Отмена')
    page.keyboard.press('Escape')
    expect(page.locator('dialog')).not_to_be_visible()
    assert h.api('/api/events')['head_seq']==before
    draw('Закат',[('Апельсин',[2,3,4,5,6,7,10,11]),('Коралловый',[12,13,16,17,18,19,22,23]),
                 ('Синий',[20,21,24,25,26,27,28,29]),('Графит',list(range(30,36)))])
    create('Мозаика на Подоле',True)
    expect(button('Опубликовать')).to_have_count(0)
    leave()
    enter(1)
    click('Canva')
    draw('Река',[('Бирюза',[0,1,6,7,8,12,13,14,15,19,20,21,22,26,27,28,29,33,34,35]),
                 ('Синий',[18,24,25,30,31,32]),('Апельсин',[4,5,10,11])])
    click('Внести вклад')
    label('Моя роль').select_option('layout')
    click('Подтвердить вклад')
    saved()
    label('Раскладка').select_option('column')
    click('Изменить макет')
    saved()
    if width==768: shot('board')
    leave()
    enter(0)
    click('Canva')
    publish()
    click('В Dribbble')
    click('Показать')
    saved()
    click('Dribbble')
    expect(page.locator('#work')).to_contain_text('Закат')
    if width==390: shot('shot')
    board=h.api('/app/api/creative',dict(world_id=wid,op={'kind':'read'}))['cases'][0]['id']
    click('Кейс №'+str(board))
    expect(page.locator('#case-'+str(board))).to_be_focused()
    leave()
    enter(2)
    click('Canva')
    draw('Ночная афиша',[('Графит',[0,1,2,3,4,5,6,7,12,18,24,30,31,32,33,34,35,29,23,17,11]),
        ('Синий',[8,9,10,13,16,19,22,25,26,27,28]), ('Коралловый',[14,15,20,21])])
    create('Фестиваль во дворе')
    publish()
    leave()
    enter(3)
    label('Первое портфолио').select_option(str(a))
    label('Второе портфолио').select_option(str(b))
    click('Сравнить')
    expect(page.locator('#work')).to_contain_text('Разных кейсов: 1')
    label('Второе портфолио').select_option(str(c))
    click('Сравнить')
    expect(page.locator('#work')).to_contain_text('Разных кейсов: 2')
    expect(button('Пригласить №'+str(b))).to_have_count(0)
    shot('compare')
    marker=h.api('/api/events')['head_seq']
    lost=[]
    def drop(route):
        if route.request.post_data_json['op']['kind']=='command' and not lost:
            res=route.fetch()
            assert res.json()['accepted']
            lost.append(1)
            route.abort()
        else:
            route.continue_()
    page.route('**/app/api/creative',drop)
    click('Пригласить №'+str(a))
    click('Отправить')
    expect(button('Повторить тот же запрос')).to_be_visible()
    if width==768: shot('retry')
    click('Повторить тот же запрос')
    expect(status).to_contain_text('Уже записано')
    page.unroute('**/app/api/creative',drop)
    assert len(lost)==1 and h.api('/api/events')['head_seq']==marker+1
    leave()
    enter(0)
    click('Приглашения')
    click('Мне интересно')
    saved()
    expect(page.locator('#work')).to_contain_text('Есть интерес')
    if width==1440: shot('invite')
    click('Кейс №'+str(board))
    expect(page.locator('#case-'+str(board))).to_be_focused()
    leave()
    enter(1)
    click('Отозвать показ')
    click('Отозвать')
    saved()
    expect(page.locator('#work')).not_to_contain_text('Мозаика на Подоле')
    leave()
    h.close()
    h.load(wid)
    page.reload(wait_until='domcontentloaded')
    expect(page.locator('#work')).to_contain_text('Фестиваль во дворе')
    expect(page.locator('#work')).not_to_contain_text('Мозаика на Подоле')
    click('Dribbble')
    expect(page.locator('#work')).not_to_contain_text('Закат')
    click('Behance')
    if width==1440: shot('withdraw')
    # Delay a real read and change the open world before delivering it.
    # A MutationObserver must not see even a transient old title.
    page.evaluate("""() => {
      window.leaks=0;
      window.checkOld=new MutationObserver(() => {
        if(window.switched && document.body.innerText.includes('Фестиваль во дворе')) window.leaks++;
      }); window.checkOld.observe(document.body,{childList:true,subtree:true});
    }""")
    switched=[]
    def delay(route):
        if route.request.post_data_json['op']['kind']=='read' and not switched:
            res=route.fetch()
            assert 'Фестиваль во дворе' in res.text()
            assert 'Обновляю' in status.inner_text()
            assert page.locator('#work').inner_text()==''
            switched.append(h.make(seed+100))
            page.evaluate('window.switched=true')
            route.fulfill(response=res)
        else: route.continue_()
    page.route('**/app/api/creative',delay)
    click('Обновить')
    expect(status).to_contain_text('Доступ потерян')
    assert len(switched)==1 and page.evaluate('window.leaks')==0
    page.unroute('**/app/api/creative',delay)
    page.get_by_role('link',name='← Мои миры').click()
    page.wait_for_url('**/menu/#worlds')
    expect(page.locator('[data-id="'+switched[0]+'"] [data-a=creative]')).to_be_visible()
    assert not errors,errors
    print(json.dumps(dict(width=width, seed=seed, world=wid, authors=[a,b], competitor=c, client=d,
         invitation=marker+1, duplicate_events=0, leaked_frames=0, stale_world=switched[0])),flush=True)


if __name__=='__main__':
    folder=Path(sys.argv[2]); folder.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True,executable_path=os.environ.get('CHROMIUM'))
        for i,width in enumerate([390,768,1440]):
            with tempfile.TemporaryDirectory() as temp, launch(sys.argv[1],temp,True) as h:
                p=browser.new_page(viewport=dict(width=width,height=960),reduced_motion='reduce')
                try:
                    run(h,p,width,int(sys.argv[3])+i,folder)
                except Exception:
                    print(p.locator('body').inner_text()[:1000],file=sys.stderr)
                    raise
                finally:
                    p.close()
        browser.close()
