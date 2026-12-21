"""Chromium against real loopback R6: synthetic records only. No provider credentials."""
import argparse
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import urllib.request
import urllib.error
import zipfile
from playwright.sync_api import sync_playwright, expect

arg=argparse.ArgumentParser()
arg.add_argument("desktop",type=Path)
arg.add_argument("out",type=Path)
arg.add_argument("--seed",type=int,default=135012)
cfg=arg.parse_args();out=cfg.out.resolve();out.mkdir(exist_ok=True,parents=True)
root=Path(__file__).resolve().parents[3]
def req(path,data=None):
    h={"X-AIWorld":"1","Content-Type":"application/json"} if data is not None else {}
    r=urllib.request.Request(base+path,data=None if data is None else json.dumps(data).encode(),headers=h)
    with urllib.request.urlopen(r,timeout=20) as res:return json.load(res)
with tempfile.TemporaryDirectory(prefix="135-screen-") as d,sync_playwright() as pw:
    with socket.socket() as sock:sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
    base=f"http://127.0.0.1:{port}"
    proc=subprocess.Popen([str(cfg.desktop.resolve()),"--session-settings","--no-browser","--data",d,"--port",str(port)],
        cwd=root,env=dict(os.environ,AIWORLD_HOME=str(root)),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(180):
            try:req("/app/api/worlds");break
            except OSError:time.sleep(.1)
        req("/app/api/settings",{"mode":"mock","check_updates":False})
        world=req("/app/api/worlds",{"name":"Синтетический мир №135","residents":20,"seed":cfg.seed,"open":False})["id"]
        route="/app/api/worlds/"+world+"/teamwork"
        studio=req("/app/api/worlds",{"name":"Контроль ожидающего редактора","residents":5,"seed":cfg.seed+1,"open":False,"studio":True})["id"]
        try:req("/app/api/worlds/"+studio+"/teamwork",{"method":"view","actor":0})
        except urllib.error.HTTPError as e:assert e.code==400 and "студии" in json.load(e)["error"]
        else:raise AssertionError("uncommitted studio unexpectedly readable")
        browser=pw.chromium.launch(headless=True,executable_path=os.getenv("CHROMIUM","/usr/bin/chromium"),args=["--disable-gpu"])
        page=browser.new_page(viewport={"width":768,"height":930});errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)));page.set_default_timeout(10000)
        def enter(actor):
            with page.expect_response(lambda r:route in r.url and r.request.post_data_json.get("method")=="view"):
                page.locator("#actor").select_option(str(actor))
            expect(page.locator("#status")).to_contain_text("Минута")
        def act(label):
            with page.expect_response(lambda r:route in r.url and r.request.post_data_json.get("method")=="act") as res:
                page.get_by_role("button",name=label,exact=True).click()
            assert res.value.ok,res.value.text()
            expect(page.locator("#status")).to_have_text("Сохранено · №"+str(res.value.json()["seq"]))
        def choose(caption,submit,value):
            # Verify the exact visible field caption, then find its select in the
            # relevant form. get_by_label(exact=True) also sees embedded option text.
            form=page.get_by_role("button",name=submit,exact=True).locator("xpath=ancestor::form")
            field=form.locator("label").filter(has_text=caption)
            assert field.count()==1 and field.locator("select").count()==1
            assert field.evaluate("(e)=>e.firstChild.textContent.trim()")==caption
            expect(field.locator("select")).to_be_visible()
            field.locator("select").select_option(str(value))
        def summary(label):page.locator("summary").filter(has_text=label).first.click()
        page.goto(base+"/menu/#worlds")
        entry=page.locator("#wl .slot").filter(has_text="Синтетический мир №135").get_by_role("button",name="Рабочая область",exact=True);entry.focus();page.keyboard.press("Enter")
        page.wait_for_url("**/teamwork135.html?world=*");expect(page.locator("#status")).to_contain_text("Минута")
        act("Включить эксперимент")
        a,b,c=[r["id"] for r in req(route,{"method":"view","actor":0})["residents"][:3]]
        enter(a);page.get_by_label("Название",exact=True).fill("Студия карт");act("Создать")
        summary("Участники и роли");choose("Житель","Пригласить",b);act("Пригласить")
        enter(b);act("Вступить");page.get_by_text("Студия карт",exact=True).wait_for()
        w=page.locator("article").filter(has=page.get_by_role("heading",name="Студия карт"))
        w.get_by_label("Название",exact=True).fill("Атлас маршрутов")
        w.get_by_label("Текст первой редакции").fill("Размечены два маршрута.");act("Сохранить документ")
        enter(a);summary("История и обсуждение");act("Опубликовать точную редакцию")
        link=page.get_by_role("link",name="Открытая ссылка на редакцию",exact=False).get_attribute("href")
        summary("Редактировать");page.get_by_label("Новый текст").fill("Синтетическая закрытая правка")
        other=req(route,{"method":"view","actor":b});team=other["spaces"][0];docid=next(iter(team["docs"]))
        req(route,{"method":"act","actor":b,"scope":other["scope"],"rev":other["rev"],"world_rev":other["world_rev"],
            "key":"browser-role-b","op":{"type":"edit","space":team["id"],"doc":int(docid),"base":team["docs"][docid]["versions"][-1]["id"],"text":"Промежуточная редакция коллеги"}})
        page.get_by_role("button",name="Сохранить новую редакцию",exact=True).click()
        expect(page.locator("#status")).to_contain_text("черновик")
        expect(page.get_by_label("Новый текст")).to_have_value("Синтетическая закрытая правка")
        expect(page.locator("pre").filter(has_text="Промежуточная редакция коллеги")).to_be_visible()
        act("Сохранить новую редакцию")
        summary("Предложить решение");page.get_by_label("Решение или задача").fill("Сверить маршрут");choose("Исполнитель","Предложить",b);act("Предложить")
        act("Согласен");enter(b);act("Не согласен");enter(a);act("Зафиксировать решение")
        expect(page.get_by_text("не принято",exact=False)).to_be_visible()
        summary("Журнал вкладов")
        for width in (390,768,1440):
            page.set_viewport_size({"width":width,"height":900})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),width
            page.get_by_text("Студия карт",exact=True).scroll_into_view_if_needed()
            page.screenshot(path=out/f"teamwork-{width}.jpg",type="jpeg",quality=72,full_page=True)
        public=browser.new_page();public.goto(link);expect(public.locator("#body pre")).to_have_text("Размечены два маршрута.")
        assert "закрытая правка" not in public.locator("main").inner_text()
        enter(c);expect(page.get_by_text("У этого жителя пока нет",exact=False)).to_be_visible()
        assert "Синтетическая закрытая правка" not in page.locator("main").inner_text()
        page.reload();expect(page.locator("#status")).to_contain_text("Минута");enter(a)
        act("Отозвать ссылку");public.reload();expect(public.locator("#status")).to_contain_text("недоступна")
        page.get_by_role("link",name="Мои миры",exact=False).focus();page.keyboard.press("Enter");entry.wait_for()
        exported=req("/app/api/export",{"world":world})
        with urllib.request.urlopen(base+exported["url"],timeout=30) as response:raw=response.read()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            assert "world/world.db" not in z.namelist()
            assert all("Синтетическая закрытая правка".encode() not in z.read(f) for f in z.namelist())
        assert not errors,errors
        print(json.dumps({"seed":cfg.seed,"widths":[390,768,1440],"keyboard_menu_and_back":True,"real_r6_loopback":True,"native_default_export_excludes_private_journal":True,"browser_errors":errors}))
    except Exception:
        if "page" in locals():
            print("observed status:", page.locator("#status").all_text_contents())
            print("visible forms:",page.locator("form:visible button").all_text_contents())
            print("details:", page.locator("details[open] > summary").all_text_contents())
            page.screenshot(path=out/"diagnostic.jpg",quality=65,type="jpeg")
        raise
    finally:
        proc.terminate()
        try:proc.wait(6)
        except subprocess.TimeoutExpired:proc.kill();proc.wait()
