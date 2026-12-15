"""Real R6/Chromium & restart; synthetic writer, not a model benchmark."""
import argparse
import json
import os
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from playwright.sync_api import expect, sync_playwright

from experiment import payload_for, request, response, send, tools, serve, corpus

TITLE = "Архивист трамвайных звуков"
MESSAGE = ("Марта Зарічна, 29 лет. Город: Киев; профессия: " + TITLE
           + "; график: неполный день; оклад: 3400 грн. Собирает записи трамваев района.")

def exercise(app, writer):
    route, params = request(app, corpus()["D01"], "C")
    params["message"] = MESSAGE
    def case(change, code, calls, *, fill=False, body=None):
        def reply(raw):
            ctx = json.loads(raw["messages"][1]["content"])
            if "missing" in ctx:
                assert fill and ctx["missing"] == ["portrait.history.childhood"]
                return response({"fill":{ctx["missing"][0]:"В детстве слушала перестук старых трамваев."}})
            result = writer(raw)
            change(result)
            return response(result)
        status, got = send(app, route, dict(body or params, fill_missing=fill), reply)
        assert (status, len(app.model.sent)) == (code,calls), (status,got)
        if status == 200:
            assert got["calls"]==calls
        assert all(p["model"]==tools.SECOND for p in app.model.sent)
        return got
    def forget(r):
        del r["person"]["portrait"]["history"]["childhood"]
    for key,bad in (("age",46), ("name","Марта Новая"), ("cash","200"), ("real",True), ("id",6)):
        case(lambda r:r["person"].update({key:bad}),502 if key in ("age","name") else 422,1,fill=True)
    case(lambda r:r["person"]["occupation"].update(schedule="shifts"),502,1)
    case(lambda r:r.update(person={"name":"Марта Зарічна","age":29}),502,1,fill=True)
    case(forget,422,1)
    got=case(forget,200,2,fill=True)
    assert got["person"]["portrait"]["history"]["childhood"].startswith("В детстве")
    short = dict(params,message="Имя: Вера; возраст: 32; возраст: 18.")
    assert case(lambda _:None,200,0,body=short)["person"] is None
    for key in ["age","name","cash","wage","portrait.appearance.height_cm"]:
        target = next(x for x in corpus().values() if x["scope"]==key)
        path, data = request(app,target,"C")
        data["scene"]={"locks":[key]}
        status, got=send(app,path,data,lambda _:None)
        assert status==422 and not app.model.sent and "защищено" in got["error"]
    path, data=request(app,corpus()["E17"],"C")
    for k in ["portrait.biography","age","real","id"]:
        status, got=send(app,path,data,lambda _:response({"reply":"ошибка","changes":{k:3}}))
        assert status==422 and len(app.model.sent)==1 and "защищено" in got["error"]
    assert app.api(app.prefix+"prepare", {"offline":True})["people"] == app.data["people"]
    # The explicit local edit can omit a provider. A request for model prose
    # cannot use that route to fall through to a default model.
    path, data = request(app,corpus()["E01"],"C")
    data.pop("model_id")
    status,got = send(app,path,data,lambda _:None)
    assert status == 200 and got["changes"] == {"age":46} and not app.model.sent
    data["scope"]="portrait.headline"
    status,_ = send(app,path,data,lambda _:None)
    assert status == 409 and not app.model.sent
    data.pop("revision")
    data["scope"]="age"
    status,_ = send(app,path,data,lambda _:None)
    assert status == 409 and not app.model.sent
    print("22 API assertions: guarded facts, fill, locks, scope, local-only route, no writes",flush=True)

def fetch(app, path):
    with urlopen(app.base+"/api/"+path,timeout=20) as f:
        return json.load(f)

def browser(app, writer, folder):
    app.model.sent=[]
    app.model.reply=lambda p:response(writer(p))
    before=app.data["people"]
    assert len(before)==5
    errors=[]
    with sync_playwright() as pw:
        chromium=pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"),args=["--disable-dev-shm-usage"])
        page=chromium.new_page(viewport={"width":1440, "height":1060}, reduced_motion="reduce")
        page.set_default_timeout(20000)
        page.on("pageerror", lambda e:errors.append(str(e)))
        page.on("dialog",lambda d:d.accept())
        def shot(name):
            if not folder:return
            folder.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=folder/(name+".jpg"),quality=87, animations="disabled")
        page.goto(app.ui)
        page.locator("[data-do=create]").click()
        panel=page.locator("dialog[open]")
        box=panel.locator("[data-verified]")
        submit=panel.locator("[data-tool=draft-model]")
        add=panel.locator("[data-tool=draft-add]")
        desc=panel.get_by_label("Описание нового героя")
        expect(box).not_to_be_checked()
        box.check()
        desc.fill("Имя: Марта; возраст: 36; возраст: 46.")
        submit.click()
        expect(panel.locator(".st-draft-note")).to_contain_text("разные значения")
        assert not add.count() and not app.model.sent
        desc.fill(MESSAGE)
        submit.click()
        expect(add).to_be_enabled()
        expect(panel.locator(".st-fact-review")).to_contain_text("График")
        expect(panel.locator("article strong")).to_have_text("Марта Зарічна")
        assert panel.locator('.st-origin[data-known=true]').count()>=3
        assert app.api(app.prefix+"prepare", {"offline":True})["people"]==before
        shot("preview")
        page.set_viewport_size({"width":390,"height":844})
        expect(panel.locator(".st-fact-review")).to_be_visible()
        assert panel.evaluate("e => e.scrollWidth <= e.clientWidth + 1")
        page.set_viewport_size({"width":1440,"height":1060})
        panel.locator("[data-tool=draft-discard]").click()
        assert not add.count()
        submit.click()
        expect(add).to_be_enabled()
        box.uncheck()
        expect(add).to_be_disabled()
        box.check()
        submit.click()
        expect(add).to_be_enabled()
        assert len(app.model.sent)==3,len(app.model.sent)
        add.click()
        age=page.locator("[data-k=age][type=number]")
        bio=page.locator('[data-k="portrait.biography"]')
        expect(age).to_have_value("29")
        original=bio.input_value()
        assert original.startswith("Марта Зарічна")
        page.wait_for_function("document.querySelector('.st-bar [role=status]')?.textContent.includes('на устройстве')")
        shot("accepted")
        def ask_age():
            page.locator("[data-path=age]").click()
            opt=page.locator(".st-chat [data-verified-edit]")
            expect(opt).not_to_be_checked()
            opt.check()
            page.locator(".st-chat form textarea").fill("Измени только возраст на 36, нет, 46 лет.")
            page.locator(".st-chat form button").click()
            expect(page.locator("[data-do=apply]")).to_be_visible()
            expect(page.locator(".st-diff b")).to_have_count(1)
            expect(page.locator(".st-diff")).to_contain_text("46")
            expect(age).to_have_value("29")
            assert len(app.model.sent)==3,len(app.model.sent)
        ask_age()
        page.wait_for_function("document.querySelector('.st-bar [role=status]')?.textContent.includes('на устройстве')")
        shot("age")
        page.locator("[data-do=reject]").click()
        expect(age).to_have_value("29")
        if page.locator(".st-chat-close").is_visible():
            page.locator(".st-chat-close").click()
        ask_age()
        page.locator("[data-do=apply]").click()
        expect(age).to_have_value("46")
        expect(bio).to_have_value(original)
        page.locator("[data-do=undo]").click()
        expect(age).to_have_value("29")
        ask_age()
        page.locator("[data-do=apply]").click()
        expect(age).to_have_value("46")
        assert app.api(app.prefix+"prepare", {"offline":True})["people"]==before
        page.wait_for_function("document.querySelector('.st-bar [role=status]')?.textContent.includes('на устройстве')")
        page.reload()
        expect(age).to_have_value("46")
        expect(bio).to_have_value(original)
        page.locator('[data-do=start]').click()
        page.locator('#st-decision [data-answer=yes]').click()
        page.wait_for_url(lambda u:u.split('#')[0]==app.base+"/")
        saved=fetch(app,"resident/6")
        assert saved["age"]==46 and saved["name"]=="Марта Зарічна"
        assert saved["portrait"]["biography"]==original
        assert saved["work"]["profession"]==TITLE and saved["work"]["wage_uah"]==3400
        assert saved["work"]["occupation"]==dict(field="music",schedule="part_time")
        assert len(fetch(app,"world")["residents"])==6
        assert not errors and len(app.model.sent)==3, (errors,len(app.model.sent))
        print("Chromium",chromium.version,"preview, decline, invalidate, add, age correction, reject, undo, reload, confirm",flush=True)
        chromium.close()
        return saved

def check(exe, shots):
    exe=str(exe.resolve())
    pristine=tools.Model.do_POST
    try:
        with TemporaryDirectory() as folder:
            tools.Model.do_POST=serve
            with tools.desktop(exe, folder) as app:
                app.setup()
                app.world(37005)
                wid=app.world_id
                ref=json.loads(payload_for(app,"D01","A")["messages"][1]["content"])
                original=tools.fixture(dict(ref,message="full fixture"),"ПОЛНАЯ")
                def writer(payload):
                    ctx=json.loads(payload["messages"][1]["content"])
                    assert ctx["fixed"]["age"]==29 and ctx["schedule"]=="part_time"
                    row=deepcopy(original)
                    for k,v in ctx["fixed"].items():
                        assert row["person"].pop(k)==v
                    del row["person"]["occupation"]["schedule"]
                    # Return only the keys the writer can see. Do not silently
                    # lend it keys (or values) from the legacy long sample.
                    def prune(block,shape):
                        if not isinstance(block,dict):
                            return
                        for key in list(block):
                            if key not in shape:
                                del block[key]
                            elif key!="languages":
                                prune(block[key],shape[key])
                    prune(row["person"],ctx["sample"])
                    return row
                exercise(app,writer)
                saved=browser(app,writer,shots)
            with tools.desktop(exe,folder) as app:
                app.api(f"worlds/{wid}/open",{})
                reloaded=fetch(app,"resident/6")
                for key in ("id","age","name","work","portrait"):
                    assert reloaded[key]==saved[key],key
                assert len(fetch(app,"world")["residents"])==6
                print("Fresh R6 process: 6 people, id/age/name/work/portrait match; local fixture only")
    finally:
        tools.Model.do_POST=pristine

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("exe",type=Path)
    p.add_argument("--shots",type=Path)
    args=p.parse_args()
    check(args.exe,args.shots)
