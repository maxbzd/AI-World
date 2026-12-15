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
    bad=case(lambda r:r.update(date="2019"),422,1)
    assert "нарушила формат" in bad["error"] and "unknown field" not in bad["error"]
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
    print("23 API assertions: guarded facts, fill, locks, scope, local-only route, no writes",flush=True)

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
        def disputed(payload):
            row=writer(payload)
            block=row["person"]["portrait"]
            block["biography"]="Марта Зарічна, 36 лет, слушает шум города. "+block["biography"]
            return response(row)
        app.model.reply=disputed
        desc.fill(MESSAGE)
        submit.click()
        agree=panel.locator("[data-agree]")
        expect(agree).to_be_visible()
        expect(panel.locator("aside.st-dispute")).to_contain_text("возраст в тексте")
        expect(add).to_be_disabled()
        shot("dispute")
        agree.check()
        expect(add).to_be_enabled()
        desc.fill(MESSAGE+" Любит прогулки.")
        agree.uncheck()
        agree.check()
        expect(add).to_be_disabled()
        panel.locator("[data-tool=draft-discard]").click()
        app.model.reply=lambda p:response(writer(p))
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
        assert len(app.model.sent)==4,len(app.model.sent)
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
            assert len(app.model.sent)==4,len(app.model.sent)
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
        assert not errors and len(app.model.sent)==4, (errors,len(app.model.sent))
        print("Chromium",chromium.version,"preview, disputed biography, decline, invalidate, add, age correction, reject, undo, reload, confirm",flush=True)
        chromium.close()
        return saved

# New, out-of-sample *syntax* regressions. Not an independent model benchmark.
def regressions(app):
    trials=[
        ("age","Смени только возраст: 81",81),("age","Сделай ей 54 года",54),
        ("age","Возраст:52.",52),("age","Ему 21 год. Нет, поправка: 24.",24),
        ("age","Сейчас ей 41 год, больше ничего не менять.",41),
        ("age","Поменяй возраст на 36, поправка: 57.",57),
        ("age","Укажи возраст: 68",68),("age","31, нет, 42.",42),
        ("cash","Наличные: 2 000 грн + 130 грн",2130),("cash","На руках: 4 300 ₴",4300),
        ("wage","Поставь оклад 12 125 грн",12125),("wage","Оклад: 9000 + 1200",10200),
        ("name","Переименуй в «Ян-Свен Даль».","Ян-Свен Даль"),("name","Имя: О'Лири Грей","О'Лири Грей"),
        ("name","Обнови имя на Лидия Век","Лидия Век"),("portrait.appearance.height_cm","Рост: 191 см",191),
        ("portrait.appearance.height_cm","Укажи рост 162 см",162),("cash","Сумма на руках: 1000 грн",1000),
        ("age","Смени возраст на 65",65),("age","Возраст 48, нет, 56 лет!",56)]
    rejected=[
        ("age","Оставь возраст прежним."),("age","Ей 48, а мне 22 года."),
        ("age","Возраст: 21 или 22"),("wage","Оклад: 200 долларов."),
        ("name","Имя: Ира Или Таня"),("age","Возраст: 33.9 года")]
    for scope,msg,value in trials+[(k,s,None) for k,s in rejected]:
        path,params=request(app,dict(message=msg,scope=scope),"C")
        params.pop("model_id")
        status,data=send(app,path,params,lambda _:None)
        if value is None:
            assert status==422,(msg,status,data)
        else:
            assert status==200 and data["changes"]=={scope:value},(msg,status,data)
        assert not app.model.sent
    print(f"Local grammar: {len(trials)} single edits + {len(rejected)} refusals; no model",flush=True)

def engineer(app):
    """The game, not the LLM, must accept these salary and shift constraints."""
    app.world(37006)
    data=app.data
    raw=json.loads(payload_for(app,"D01","A")["messages"][1]["content"])
    full=tools.fixture(dict(raw,message="full fixture"),"ПОЛНАЯ")
    msg=("Имя: Всеволод Ясный; возраст: 36, нет, 46; пол: мужской; город: Киев; район: obolonskyi; "
         "профессия: инженер; оклад: 12 200 грн; график: смены; наличные: 3500 грн + 240 грн. "
         "Переставляет столы в цехе, остаётся наёмным работником.")
    path,args=request(app,dict(message=msg,scope=None),"C")
    expected=dict(name="Всеволод Ясный",age=46,sex="male",city="kyiv",district="obolonskyi",
                  profession="инженер",wage=12200,cash=3740)
    def answer(payload):
        ctx=json.loads(payload["messages"][1]["content"])
        assert ctx["fixed"]==expected and ctx["schedule"]=="shifts"
        p=full["person"]
        for k in expected:p.pop(k,None)
        p["occupation"]={"field":"engineering"}
        # Synthetic, hand-authored fixture material only, never a production fallback.
        x=p["portrait"]
        x.update(headline="Миллиметр до удобного прохода",
            essence="В конце смены меня радует тишина. Особенно когда никто больше не задевает ящики тележкой.",
            biography="Дед показал Всеволоду, как чертить план комнаты на миллиметровке. Всеволод Ясный принёс привычку в цех. Сейчас он передвигает столы, чтобы новые сотрудники не цеплялись за углы.")
        x["appearance"].update(style="Рукава рубашки аккуратно закатаны",distinguishing="Пятно чернил на пальцах")
        x["mind"].update(education="Политехникум",way_of_thinking="Рисует схемы",talents=["Видит пропорции"])
        x["history"].update(childhood="Склеивал с дедом города из бумаги",family="Близок с дедом",
                            career="Наёмный инженер в цехе",turning_points=["Сменил завод"])
        x["relationships"].update(friends="Друг с завода",love_life="Живёт с женой")
        x["goals"]={"short_term":["Расширить проход"],"long_term":["Остаться инженером на заводе"]}
        x["daily_life"].update(habits=["Подписывает ящики"],hobbies=["Макеты"],home="Двушка недалеко от метро")
        return response(full)
    status,out=send(app,path,args,answer)
    assert status==200 and out["calls"]==1,(status,out)
    person=out["person"]
    assert all(person[k]==v for k,v in expected.items())
    assert person["occupation"]=={"field":"engineering","schedule":"shifts"}
    assert app.api(app.prefix+"prepare",{"offline":True})["people"]==data["people"]
    app.api(app.prefix+"start",dict(people=data["people"]+[person],revision=data["revision"],photos={}))
    saved=fetch(app,"resident/6")
    world=fetch(app,"world")
    assert saved["work"]["occupation"]==person["occupation"] and saved["work"]["wage_uah"]==12200
    assert saved["age"]==46 and world["residents"][-1]["cash_uah"]==3740
    assert not any(b["owner"]==6 for b in world["businesses"])
    print("R6 accepted: employee, shifts, engineering, UAH 12 200 and 3 740; no firm",flush=True)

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
                regressions(app)
                exercise(app,writer)
                saved=browser(app,writer,shots)
            with tools.desktop(exe,folder) as app:
                app.api(f"worlds/{wid}/open",{})
                reloaded=fetch(app,"resident/6")
                for key in ("id","age","name","work","portrait"):
                    assert reloaded[key]==saved[key],key
                assert len(fetch(app,"world")["residents"])==6
                app.setup()
                engineer(app)
                print("Fresh R6 process: 6 people, id/age/name/work/portrait match; local fixture only")
    finally:
        tools.Model.do_POST=pristine

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("exe",type=Path)
    p.add_argument("--shots",type=Path)
    args=p.parse_args()
    check(args.exe,args.shots)
