"""Fresh Chromium context per width on actual extracts, no remote services."""
from pathlib import Path
import json
import os
import sys

from playwright.sync_api import sync_playwright, expect

PAGE = Path(__file__).resolve().parents[3] / 'viewer/app/knowledgecheck/index.html'
WIDTHS = (390,768,1440)


def browser_case(browser, folder, width, out):
    ctx = browser.new_context(viewport={'width': width, 'height':900}, offline=True, locale='ru-RU')
    ctx.add_init_script("""const normal=File.prototype.text;
      File.prototype.text=function(){
        if (this.name!=='pending.json') return normal.call(this);
        return new Promise(done=>window.resume=async()=>done(await normal.call(this)));
      };""")
    page = ctx.new_page()
    errors = []
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.on("request",lambda r:errors.append(r.url) if not r.url.startswith('file:') else None)
    page.set_default_timeout(4000)
    page.goto(PAGE.as_uri())
    file = page.locator('#file')
    state = page.locator('#state')
    rows = page.locator('#rows')
    private = page.locator('#private')
    public = page.locator('#public')
    def load(name):
        file.set_input_files(folder/(name+'.json'))
        expect(page.locator('#work')).to_be_visible()

    def inject(name,blob):
        file.set_input_files({"name":name+".json","mimeType":"application/json","buffer":blob})

    def delayed():
        inject("pending",(folder/"owner.json").read_bytes())
        expect(state).to_have_text("Проверяем связи…")
        expect(rows).to_be_empty()

    def shot(label):
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        if out:
            page.screenshot(path=out/f"{width}-{label}.jpg",quality=85,full_page=True)

    load('base')
    expect(private).to_be_disabled()
    if (folder/"history.json").exists():
        load("history")
        private.click()
        expect(rows).to_contain_text('Подписка на автора')
        assert "Индекс" not in rows.inner_text()
    load('empty')
    expect(rows).to_contain_text('Публикаций пока нет')
    delayed()
    page.locator('#clear').click()
    page.evaluate("window.resume()")
    expect(rows).to_be_empty()
    expect(page.locator('#work')).to_be_hidden()
    delayed()
    load("public")
    page.evaluate("window.resume()")
    expect(private).to_be_disabled()
    assert 'Индекс' not in rows.inner_text()
    assert len(rows.locator("article").all())==3
    shot('public')
    inject('damaged',b'{"invalid":')
    expect(state).to_contain_text('Снимок не открыт')
    expect(rows).to_be_empty()
    load("none")
    private.click()
    expect(rows).to_contain_text('Нет подтверждённых')
    load("unread")
    expect(rows).to_contain_text("Поправка")
    private.click()
    expect(rows).to_contain_text("Индекс 50/100")
    assert "Поправка" not in rows.inner_text() and "75/100" not in rows.inner_text()
    load('owner')
    query = page.locator('#query')
    query.fill('неизвестная_тема')
    expect(rows).to_contain_text('Ничего не найдено')
    query.fill('№1')
    expect(rows.locator("article")).to_have_count(1)
    query.fill('')
    private.focus()
    page.keyboard.press('Enter')
    expect(rows).to_contain_text('Индекс 75/100')
    expect(rows).to_contain_text('Индекс 50/100')
    expect(rows).to_contain_text('Подписка на №20 подтверждена')
    shot('personal')
    last = rows.locator("button").last
    last.focus()
    before=page.evaluate("scrollY")
    page.keyboard.press('Enter')
    expect(page.locator('#detail')).to_contain_text('Поправка')
    expect(page.locator('#detail')).to_contain_text('Событие атрибуции')
    if width==768:
        shot('source')
    page.keyboard.press('Escape')
    expect(last).to_be_focused()
    delta = abs(page.evaluate("scrollY")-before)
    assert delta <= 1,delta
    public.click()
    assert 'Индекс' not in rows.inner_text()
    # The only synthetic inputs below are malformed or text-only controls.
    fake=json.loads((folder/"owner.json").read_bytes())
    fake["posts"][0]["text"]='<img src=x onerror="window.bad=true">'
    inject("markup",json.dumps(fake).encode())
    expect(rows).to_contain_text("<img src=")
    expect(rows.locator("img")).to_have_count(0)
    fake['personal']['actions'][0]['target']['version']+=1
    inject("future",json.dumps(fake).encode())
    expect(state).to_contain_text('Снимок не открыт')
    assert not errors,errors
    ctx.close()
    return {"seed":int(folder.name),"width":width,"back_px":delta,"browser":browser.version,
            "errors":errors,"cancelled":True,"stale_ignored":True,"rejected":["malformed","future"]}


def main():
    if not __debug__:
        raise RuntimeError("Assertions are required")
    phase=Path(sys.argv[1]).resolve()
    dirs=sorted(x for x in phase.iterdir() if x.is_dir() and x.name.isdecimal())
    if len(dirs) not in (3,6):
        raise ValueError("Expected a full batch")
    shots=phase/"screens"
    shots.mkdir(exist_ok=True)
    if len(sys.argv) not in (2,3) or (len(sys.argv)==3 and sys.argv[2]!='--fresh-process'):
        raise SystemExit('browser.py PHASE_DIR [--fresh-process]')
    fresh=len(sys.argv)==3
    with sync_playwright() as p:
        def launch():
            return p.chromium.launch(executable_path=os.environ.get('CHROMIUM'),
                     args=['--no-sandbox','--disable-dev-shm-usage'])
        shared=None if fresh else launch()
        try:
            for i,width in enumerate(WIDTHS):
                for j in range(i,len(dirs),3):
                    browser=launch() if fresh else shared
                    try:
                        row=browser_case(browser,dirs[j],width,shots if i==j else None)
                        row["process_mode"]="fresh" if fresh else "shared"
                        print(json.dumps(row),flush=True)
                    finally:
                        if fresh:
                            browser.close()
        finally:
            if shared is not None:
                shared.close()


if __name__ == "__main__":
    main()
