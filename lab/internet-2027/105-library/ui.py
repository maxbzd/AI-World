"""Run a real local Desktop + Chromium, not a mock API or screenshot fixture."""
import json
import os
from pathlib import Path
import sys
import tempfile
from playwright.sync_api import sync_playwright, expect
from desktop import desktop


def exercise(h, page, seed, width, out):
    wid=h.make(seed)
    page.goto(h.url+'/menu/#worlds', wait_until='domcontentloaded')
    start=page.locator('[data-id="'+wid+'"] [data-a=library]')
    expect(start).to_be_visible()
    start.focus()
    page.keyboard.press('Enter')
    page.wait_for_url('**/menu/library.html*')
    by=lambda role,name: page.get_by_role(role,name=name,exact=True)
    btn=lambda name: by('button',name)
    loc=page.locator
    def click(name):
        btn(name).click()
    def shot(name):
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=out/f'{width}-{name}.jpg',type='jpeg',quality=79,full_page=True)
    expect(loc('#shelf')).to_contain_text('пока нет доступных')
    shot('empty')
    def enter(index):
        page.get_by_label('Житель',exact=True).select_option(index=index)
        click('Режим Бога')
        click('Войти')
        expect(btn('К наблюдению')).to_be_visible()
    enter(0)
    click('Новая работа')
    page.get_by_label('Название',exact=True).fill('Cancel')
    page.keyboard.press('Escape')
    expect(loc('dialog')).not_to_be_visible()
    assert h.api('/api/events')['head_seq']==17

    # Actual editing via keyboard. The first square receives the paint;
    # the arrow key must move to a different cell rather than scroll.
    click('Новая работа')
    page.get_by_label('Название',exact=True).fill('Паруса')
    page.get_by_label('Описание',exact=True).fill('Киев · эскиз №'+str(seed))
    page.get_by_label('Формат',exact=True).select_option('drawing')
    page.get_by_label('Доступ к этой версии',exact=True).select_option('reuse')
    dots=loc('button.dot')
    dots.nth(0).focus()
    page.keyboard.press('Space')
    page.keyboard.press('ArrowRight')
    page.keyboard.press('Space')
    expect(dots.nth(1)).to_have_attribute('data-color','1')
    for color,positions in [('2',[6,17,18,28,29,30,39,40,41,42,52,53,54]),
                            ('5',[19,31,32,43,44,45,55,56,57,58]),
                            ('3',[60,61,67,70,71,76,77,78,79,80,81,82,86,87,88,89,92,93])]:
        page.get_by_label('Цвет').select_option(color)
        for pos in positions:
            dots.nth(pos).click()
    if width==768: shot('compose')
    click('Сохранить')
    expect(loc('article img')).to_be_visible()
    assert loc('article img').evaluate('i => i.naturalWidth === 12 && i.naturalHeight === 8')
    link=loc('article a').get_attribute('href')
    assert link and wid in link
    click('Новая версия')
    page.get_by_label('Название',exact=True).fill('Паруса после дождя')
    page.get_by_label('Описание',exact=True).fill('Партитура <i>без записи</i>')
    page.get_by_label('Доступ к этой версии',exact=True).select_option('view')
    click('Сохранить')
    expect(loc('article')).to_have_count(2)
    expect(loc('article i')).to_have_count(0)
    expect(loc('article audio')).to_have_count(0)
    expect(btn('Слушать · 1 сек')).to_have_count(0)
    click('Новая работа')
    page.get_by_label('Название',exact=True).fill('Ветер')
    page.get_by_label('Формат',exact=True).select_option('melody')
    # Drop one genuine commit response. The repeated request must have
    # exactly the same nonce, not append a second edition or double charge.
    lost=[]
    def drop_one(route):
        req=route.request.post_data_json
        if req['op']=='command' and not lost:
            res=route.fetch()
            assert res.json()['accepted']
            lost.append(req['request']['request_id'])
            route.abort()
        else:
            route.continue_()
    page.route('**/app/api/library',drop_one)
    click('Сохранить')
    click('Повторить запрос')
    expect(loc('article')).to_have_count(3)
    page.unroute('**/app/api/library',drop_one)
    assert len(lost)==1 and h.api('/api/events')['head_seq']==20
    click('Слушать · 1 сек')
    expect(loc('audio')).to_have_count(1)
    # Keep the app's CSP intact. wait_for_function relies on dynamic eval.
    for _ in range(60):
        if loc('audio').evaluate('a => a.currentTime > 0'):
            break
        page.wait_for_timeout(50)
    else:
        raise AssertionError('no actual audio progress')
    assert loc('audio').evaluate('a => a.duration')==1
    expect(loc('article img')).to_be_visible()
    shot('shelf')
    click('Создать доску')
    page.get_by_label('Название',exact=True).fill('Путешествия')
    click('Создать')
    expect(loc('[data-board]')).to_contain_text('Без обложки')
    page.get_by_label('Соавтор',exact=True).select_option(index=1)
    click('Изменить состав')
    expect(loc('[data-board]')).to_contain_text('Вместе с')
    click('К наблюдению')
    expect(loc('article')).to_have_count(2)
    expect(loc('#shelf')).not_to_contain_text('Ветер')
    enter(1)
    click('Закрепить')
    click('На обложку')
    expect(loc('[data-board] img')).to_be_visible()
    shot('board')
    click('Создать доску')
    page.get_by_label('Название',exact=True).fill('Избранные')
    click('Создать')
    click('Перенести')
    expect(loc('[data-board]').nth(1)).to_contain_text('Паруса')
    expect(loc('[data-board]').nth(0)).to_contain_text('Без обложки')
    click('К наблюдению')
    expect(btn('Режим Бога')).to_be_visible()
    page.goto(link)
    expect(loc('article h3')).to_have_text('Паруса')
    enter(0)
    click('Снять с публикации')
    click('Закрыть версии')
    expect(loc('#notice')).to_contain_text('Сохранено')
    click('К наблюдению')
    expect(loc('#shelf')).to_contain_text('Версия недоступна')
    expect(loc('article')).to_have_count(0)
    shot('unpublished')
    # Stale response and transient network failure.
    if width==390:
        stale=[]
        def race(route):
            if route.request.post_data_json['op']=='shelf' and not stale:
                response=route.fetch()
                assert 'Открываем' in loc('#notice').inner_text() and not loc('article').count()
                old=response.json()
                # Change actual world before returning the previous response.
                h.api(f'/app/api/worlds/{wid}/open',{})
                h.api('/api/run',{'days':1})
                stale.append(old['revision'])
                route.fulfill(response=response)
            else: route.continue_()
        page.route('**/app/api/library',race)
        click('Обновить')
        expect(loc('#notice')).to_contain_text('Нет актуальных')
        page.unroute('**/app/api/library',race)
        assert len(stale)==1
        page.route('**/app/api/library',lambda route:route.abort(),times=1)
        click('Обновить')
        expect(loc('#notice')).to_contain_text('Нет актуальных')
        click('Обновить')
        expect(loc('#shelf')).to_contain_text('Версия недоступна')
    page.keyboard.press('Escape')
    expect(loc('#shelf')).to_contain_text('пока нет доступных')
    page.keyboard.press('Escape')
    page.wait_for_url('**/menu/#worlds')
    expect(start).to_be_visible()
    print(json.dumps(dict(width=width,seed=seed,lost_response_replays=1,bmp='12x8',
        audio_seconds=1,transfer=True,withdrawn=True,stale_and_error=(width==390))),flush=True)


def main(binary,seed,out):
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as profile,desktop(binary,profile,True) as h,sync_playwright() as playwright:
        browser=playwright.chromium.launch(executable_path=os.environ.get('CHROMIUM'),headless=True)
        print(json.dumps({'chromium':browser.version}),flush=True)
        for i,w in enumerate([390,768,1440]):
            page=browser.new_page(viewport={'width':w,'height':940},reduced_motion='reduce')
            failures=[]
            page.on('pageerror',lambda e:failures.append(str(e)))
            page.route('**/*',lambda r:r.continue_() if r.request.url.startswith((h.url+'/','blob:','data:')) else r.abort())
            try:
                exercise(h,page,seed+i,w,out)
                assert not failures, failures
            except Exception:
                print('Page errors:',failures,file=sys.stderr)
                page.screenshot(path=out/'failed.jpg',full_page=True)
                raise
            finally: page.close()
        browser.close()


if __name__=='__main__':
    main(sys.argv[1],int(sys.argv[2]),Path(sys.argv[3]))
