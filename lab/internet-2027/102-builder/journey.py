"""Black-box, keyboard-driven R6 journey on a private synthetic profile."""
import argparse
import json
import os
from pathlib import Path
import tempfile
import time
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright
from desktop import desktop, call


def press(page, name):
    page.get_by_role("button", name=name, exact=True).press("Enter")


def commit(page, name, ok=True):
    press(page, name)
    press(page, "Подтвердить")
    if ok:
        page.get_by_text("Записано · событие", exact=False).first.wait_for()
        page.locator("form").wait_for()


def verify_layout(page, width, shots, title):
    page.evaluate("document.fonts.ready")
    page.evaluate("Promise.all([...document.images].map(i=>i.decode()))")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert page.evaluate("[...document.querySelectorAll('article img')].every(i=>i.naturalWidth>0&&i.alt)")
    if shots:
        shots.mkdir(exist_ok=True, parents=True)
        page.evaluate("scrollTo(0,0)")
        page.screenshot(path=shots/f"{width}-{title}.jpg", full_page=True, quality=77)


def enter(page, base, actor):
    page.goto(base+"/#/people?r="+str(actor))
    page.get_by_role("link",name="Сайты мира").press("Enter")
    page.get_by_text("Сайты мира",exact=True).wait_for()
    press(page,"Редактор · режим Бога за №"+str(actor))
    page.get_by_role('heading',name="Рабочий стол").wait_for()


def add(page, key):
    page.get_by_label("Вид блока").select_option(key)
    press(page,"+ Добавить блок")
    return page.locator('fieldset').last


def journey(browser, base, width, seed, shots, sample, roles):
    errors, remote = [], []
    def tab():
        p=browser.new_page(viewport={"width":width,"height":880},locale="ru",reduced_motion="reduce")
        p.set_default_timeout(7000)
        p.on("pageerror",lambda e: errors.append(str(e)))
        p.on("request",lambda req: remote.append(req.url) if req.url.startswith("http") and not req.url.startswith(base+"/") else None)
        return p
    p, editor, reader=tab(),tab(),tab()
    def api(path,data=None):
        return call(p.request,base,path,data)
    created=api("/app/api/worlds",dict(name=f"Мастерская {seed}",residents=16,seed=seed,studio=roles))
    assert created["opened"]
    world=created["id"]
    profession = None
    if roles:
        studio = f"/app/api/studio/{world}"
        cast = api(studio+"/prepare",dict(offline=True))
        owner = next(x for x in cast["people"] if x["age"]>=18)
        profession, field = [("Учитель рисования","teaching"), ("Керамист","craft"),
                             ("Музыкант","music")][sample]
        owner.update(profession=profession, occupation=dict(field=field,schedule="freelance"), wage=0)
        assert api(studio+"/start",dict(revision=cast["revision"],people=cast["people"],photos={}))["ok"]
        actual = api('/api/world')
        assert not actual["businesses"]
        assert next(r for r in actual["residents"] if r["id"]==owner["id"])["profession"]==profession
    def journal():
        return api("/api/events?limit=500")
    def digest():
        w=api("/api/world")
        return [w["digest"],w["now_minutes"],sum(round(100*x["cash_uah"]) for x in w["residents"])]
    start=digest()
    first=journal()["head_seq"]
    actor, coauthor=[x["id"] for x in api('/api/world')["residents"] if x["age"]>=18][:2]
    titles=["Городская зарисовка","Керамика двух столиц","Концерт над городом"]
    title=titles[sample]
    published=title+" · II"
    start_time=time.perf_counter()
    enter(p,base,actor)
    p.get_by_text("Нет страниц для правки.").wait_for()
    press(p,"Создать страницу")
    p.locator('[name=route]').fill(["/course","/clay","/music"][sample])
    p.get_by_label("Заголовок страницы").fill(title)
    p.locator('textarea[name=text]').fill([
        "Нарисуем набережную и найдём точку схода.",
        "Малая серия чашек по мотивам городских панорам.",
        "Слушаем виолончель и вечерние улицы."][sample])
    if sample==0:
        b=add(p,"document")
        b.locator("[name=title]").fill("Программа курса")
        b.locator("textarea").fill("Горизонт · объём · свет")
        add(p,"contacts")
    if sample==1:
        add(p,"gallery")
        b=add(p,"portfolio")
        b.locator("[name=title]").fill("Города на глине")
        b.locator("textarea").fill("Коллекция по мотивам двух панорам")
        b=add(p,"product")
        b.locator("[name=title]").fill("Чашка «Река»")
        b.locator("[name=amount_minor]").fill("12345")
    if sample==2:
        add(p,"photo").locator("select").select_option("berlin")
        b=add(p,"schedule")
        b.locator("[name=title]").fill("Камерный сет")
        b.locator("[name=start_minute]").fill("2019-01-02T19:20")
    assert title in p.locator("aside").inner_text()
    await_ms=round((time.perf_counter()-start_time)*1000)
    assert digest()==start
    verify_layout(p,width,shots,"desk")
    press(p,"Создать черновик")
    press(p,"Отмена")
    assert journal()["head_seq"]==first
    commit(p,"Создать черновик")
    assert api("/api/builder?world_id="+world)["data"]==[]
    assert title not in str(journal())
    p.get_by_label("Номер соавтора").fill(str(coauthor))
    commit(p,"Пригласить")
    commit(p,"Опубликовать")
    old=p.get_by_text("Смотреть выпуск 1",exact=True).get_attribute("href")
    assert old and "actor=" not in old
    old_digest=digest()
    reader.goto(base+old)
    reader.locator("article.publication").wait_for()
    assert reader.locator("article.publication footer").count() == 1
    assert not reader.locator("article.publication .contacts").count()
    public_issue = api(old.replace('/builder.html?', '/api/builder?'))['data']
    assert 'owner_id' not in public_issue and 'author' not in public_issue
    if sample==0:
        reader.locator("summary").press("Enter")
        reader.get_by_text("Горизонт · объём · свет",exact=True).wait_for()
    if sample==1:
        reader.get_by_text("123.45 ₴",exact=True).wait_for()
    if sample==2:
        assert "19:20" in reader.locator("article").inner_text()
    verify_layout(reader,width,shots,"published")
    assert digest()==old_digest
    enter(editor,base,coauthor)
    press(editor,"Править")
    editor.get_by_label("Заголовок страницы").fill(published)
    assert not editor.get_by_role("button",name="Опубликовать").count()
    # Two unsaved edits on the same base. One wins, the other gets explicit comparison.
    p.get_by_label("Заголовок страницы").fill("Вторая правка")
    commit(editor,"Сохранить черновик")
    commit(p,"Сохранить черновик",False)
    p.locator(".collision").wait_for()
    assert p.get_by_label("Заголовок страницы").input_value()=="Вторая правка"
    assert published in p.locator(".collision").inner_text()
    verify_layout(p,width,shots,"conflict")
    press(p,"Взять свежую версию")
    press(p,"Подтвердить")
    p.get_by_role("button",name="Опубликовать").wait_for()
    assert p.get_by_label("Заголовок страницы").input_value()==published
    assert reader.get_by_role("heading",name=title,exact=True).count()==1
    commit(p,"Опубликовать")
    new=p.get_by_text("Смотреть выпуск 2",exact=True).get_attribute("href")
    assert new and old!=new
    p.get_by_label("Прошлый выпуск").select_option("1")
    commit(p,"Выпустить заново")
    latest=p.get_by_text("Текущая страница",exact=True).get_attribute("href")
    assert latest and "version=" not in latest
    versions=[old,new,latest]
    editor.close()
    for i,path in enumerate(versions):
        reader.goto(base+path)
        reader.locator("article.publication").wait_for()
        assert reader.locator("article h2").inner_text()==[title,published,title][i]
        assert f"Версия {i+1}" in reader.locator("article").inner_text()
    reader.go_back()
    reader.get_by_role("heading",name=published,exact=True).wait_for()
    p.locator("#back").press("Enter")
    p.locator(".drawer .rh-actions").wait_for()
    assert urlparse(p.url).fragment=="/people?r="+str(actor)
    end=digest()
    assert start[1:]==end[1:]
    rows=journal()["events"][first:]
    assert len(rows)==6
    assert all(x["payload"]=={"type":"builder"} and x["subject"] is None for x in rows)
    assert not errors+remote,(errors,remote)
    for page in [reader,p]:
        page.close()
    print(json.dumps(dict(seed=seed,width=width,world=world,owner=actor,profession=profession,editor=coauthor,observer="public",
                          first=first,last=rows[-1]['seq'],opening_and_input_ms=await_ms,before=start,after=end,
                          links=versions,versions=3,conflicts=1,errors=errors,external=remote),ensure_ascii=False),flush=True)
    return world,versions,[title,published,title],end[0]


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--seed",type=int,default=102001)
    ap.add_argument("--screens",type=Path)
    ap.add_argument("--roles",action="store_true",help="confirm the three professions through R6 Studio")
    args=ap.parse_args()
    with tempfile.TemporaryDirectory() as data,sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv("CHROMIUM"),headless=True,args=["--disable-dev-shm-usage"])
        print(json.dumps({"chromium":browser.version}))
        with desktop(data) as base:
            runs=[journey(browser,base,width,args.seed+i,args.screens,i,args.roles) for i,width in enumerate([390,768,1440])]
        for enabled in [False,True]:
            with desktop(data,enabled) as base:
                p=browser.new_page()
                p.set_default_timeout(8000)
                for world,links,titles,digest in runs:
                    call(p.request,base,f"/app/api/worlds/{world}/open",{})
                    w=call(p.request,base,"/api/world")
                    assert w["digest"]==digest and bool(w.get("builder"))==enabled
                    if not enabled:
                        assert p.request.get(base+"/api/builder?world_id="+world).status==404
                        continue
                    for path,title in zip(links,titles):
                        p.goto(base+path)
                        p.locator("article.publication").wait_for()
                        assert p.locator("article h2").inner_text()==title
                p.close()
                print(json.dumps({"enabled":enabled,"reopened":len(runs),"links":9 if enabled else 0}))
        browser.close()


if __name__=="__main__":
    main()
