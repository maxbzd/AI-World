"""R6 keyboard, ownership, dispute, retry and privacy paths, using the actual API."""
import argparse
import json
import os
from pathlib import Path
import tempfile
from playwright.sync_api import sync_playwright, expect
from desktop import API, desktop, create, dump
from scenario import Trial, target


def exercise(binary, browser, path, shots, width, seed):
    with desktop(binary,path) as (url, api, proc):
        world = create(api, seed)
        trial = Trial(api,world)
        p = browser.new_page(viewport={"width":width, "height":980},
                             reduced_motion="reduce", locale="ru-RU")
        p.set_default_timeout(6000)
        p.on("dialog",lambda d:d.accept())
        errors = []
        p.on("pageerror",lambda e:errors.append(str(e)))

        def btn(label):
            return p.get_by_role("button",name=label,exact=True)

        def press(label):
            btn(label).press("Enter")
            ready()

        def ready():
            expect(p.locator(".sheet")).to_be_visible()
            expect(p.locator("#pane")).not_to_have_attribute("inert","")
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), width

        def photo(name):
            p.evaluate("scrollTo(0,0)")
            p.screenshot(path=str(shots/f"{width}-{name}.jpg"),type="jpeg",quality=82,full_page=True)

        people = [r["id"] for r in trial.read()["people"]]
        offset=seed%5
        a,b,c,other,reader,unread=(people[offset:]+people[:offset])[:6]
        current=None

        def as_actor(who):
            nonlocal current
            p.locator("#actor").select_option(str(who))
            press("Режим Бога" if current is None else "Сменить жителя")
            current=who
            expect(p.locator("#roles small")).to_contain_text(f"№{who} ·")

        def card(n):
            return p.locator(f'[data-source="dispatch-{n}"]')

        def on_card(n, label):
            card(n).get_by_role("button",name=label,exact=True).press("Enter")
            ready()

        def root_id():
            return trial.read()["dispatches"][0]["source"]["id"]

        try:
            p.goto(url+"/menu/#worlds", wait_until="domcontentloaded")
            slot=p.locator(f'.slot[data-id="{world}"]')
            slot.locator("summary").click()
            slot.locator('[data-a="wiki"]').click()
            ready()
            expect(p.locator(".sheet h2")).to_have_text("Первая статья")
            assert len(dump(path,world))==25
            as_actor(a)
            press("Источники")
            day1,day2=("пятница","суббота") if width!=768 else ("среда","четверг")
            p.locator("#dispatch").fill("Афиша у клуба • "+day1+" в 16:00")
            if width==1440:
                # Drop a real response after commit, then retry the exact same request.
                def drop_reply(route):
                    if route.request.post_data_json["op"]!="command":
                        return route.continue_()
                    assert route.fetch().ok
                    route.abort()
                p.route("**"+API,drop_reply)
                btn("Опубликовать запись").click()
                expect(p.locator("#notice")).to_contain_text("Неизвестно")
                p.unroute("**"+API,drop_reply)
                press("Проверить тот же запрос")
                expect(p.locator("#notice")).to_contain_text("уже внесена")
            else:
                press("Опубликовать запись")
            root=root_id()
            assert len(trial.read()["dispatches"])==1
            copies=[]
            for who,outlet in ((b,"Клубный листок"),(c,"Соседская газета")):
                as_actor(who)
                press("Источники")
                on_card(root,"Прочитать источник")
                on_card(root,"Пересказать")
                p.locator("#dispatch").fill(f"{outlet}: открытие в 16:00, день — {day1}.")
                press("Опубликовать пересказ")
                copies.append(root_id())
            as_actor(a)
            press("Источники")
            for copy in copies:
                on_card(copy,"Прочитать источник")
            press("+ Статья")
            before_cancel=trial.read()["revision"]
            p.locator("#title").fill("Отменённая статья")
            press("Отмена")
            assert trial.read()["revision"]==before_cancel
            press("+ Статья")
            title="Книжная мастерская · двор "+str(seed%100)
            p.locator("#title").fill(title)
            p.locator("#body").fill(f"Первое занятие во дворе библиотеки. По местным газетам, открытие — {day1}, 16:00.")
            p.locator("#reason").fill("Сравнил два сообщения о встрече")
            press("Сохранить версию")
            expect(p.locator("#notice")).to_contain_text("Нужен доступный источник")
            for copy in copies:
                p.locator(f'[data-cite="{copy}"]').select_option("for")
            press("Сохранить версию")
            expect(p.locator(".sheet")).to_contain_text("Ссылок: 2 · Первоисточников: 1")
            article = trial.read()["pages"][0]["target"]["id"]
            as_actor(reader)
            p.get_by_label("Сборники жителей").select_option(str(a))
            p.get_by_role("searchbox").fill("мастерс")
            p.locator(f'[data-article="{article}"]').click()
            ready()
            assert trial.read(reader)["notebook"]["read"]==[]
            press("Прочитать статью")
            as_actor(other)
            press("Источники")
            p.locator("#dispatch").fill(f"Исправленное расписание: встреча перенесена. Новый день — {day2}, 15:30.")
            press("Опубликовать запись")
            opposition=root_id()
            press("← К статье")
            press("Прочитать статью")
            press("Спор · 0")
            p.locator("#talk").fill("Время на первой афише устарело. Проверьте новый график.")
            press("Добавить довод")
            expect(p.locator(".sheet")).to_contain_text("Возражение")
            as_actor(reader)
            expect(p.locator(".dispute")).to_contain_text("оспаривается")
            press("Перечитать")
            assert trial.read(reader)["notebook"]["read"][0]["disputed"]
            if width==1440:
                photo("dispute")
            as_actor(other)
            press("Править")
            p.locator("#body").fill(f"Встреча у библиотеки перенесена. В новом расписании — {day2}, 15:30.")
            p.locator("#reason").fill("Исправлено после возражения и сверки расписания")
            p.locator(f'[data-cite="{opposition}"]').select_option("for")
            press("Сохранить версию")
            as_actor(reader)
            expect(p.locator(".sheet")).to_contain_text("Прочитана v1")
            press("Прочитать статью")
            expect(p.locator(".sheet")).to_contain_text("Пересмотрено после v1")
            assert trial.read(unread)["notebook"]["read"]==[]
            photo("correction")
            press("Версии · 2")
            expect(p.locator(".diff")).to_contain_text(day1)
            expect(p.locator(".diff")).to_contain_text(day2)
            if width!=768:
                photo("versions")
            p.locator(".sheet").press("Escape")
            ready()
            expect(p.locator(".prose")).to_contain_text(day2)
            p.locator(".piece button.link").first.click()
            ready()
            expect(p.locator(".sheet h2")).to_have_text("Источники")
            press("← К статье")
            as_actor(a)
            press("Прочитать статью")
            press("Версии · 2")
            p.locator("#undo").fill("Испытание отмены без удаления v2")
            press("Вернуть v1")
            assert trial.read(article=article)["page"]["versions"][-1]["edition"]["restored"]==1
            p.get_by_label("Поздняя версия").select_option(index=0)
            expect(p.locator(".diff")).to_contain_text(day2)
            expect(p.locator(".diff")).to_contain_text(day1)
            p.reload()
            ready()
            p.locator(f'[data-article="{article}"]').click()
            ready()
            expect(p.locator(".prose")).to_contain_text(day1)
            assert "notebook" not in trial.read()
            seen=[]
            # Hold one real read until the owner has revoked that very page.
            def delayed(route):
                if route.request.post_data_json["op"]!="view":
                    return route.continue_()
                result=route.fetch()
                assert result.ok and result.json()["page"]
                trial.do(a,dict(kind="close",target=target(article,3)))
                seen.append(True)
                route.fulfill(response=result)
            p.route("**"+API,delayed)
            btn("Версии · 3").click()
            expect(p.locator("#notice")).to_contain_text("устарели")
            assert len(seen)==1 and title not in p.locator("body").inner_text()
            p.unroute("**"+API,delayed)
            press("Обновить")
            expect(p.locator(".sheet")).to_contain_text("недоступна")
            assert trial.read()["pages"]==[]
            # A real switch invalidates an already rendered screen in another window.
            twin=create(api,seed)
            assert twin!=world
            expect(p.locator("#notice")).to_contain_text("Доступ изменился",timeout=7000)
            assert not p.locator(".sheet").count()
            p.get_by_role("link",name="← Мои миры").click()
            expect(p.locator(".slot")).to_have_count(2)
            assert not errors,errors
            print(json.dumps(dict(seed=seed,width=width,world=world,root=root,retellings=copies,
                                  opposition=opposition,article=article,errors=errors,
                                  wiki_events=sum(row[2]=="wiki" for row in dump(path,world)))),flush=True)
        except Exception:
            print(p.locator("body").inner_text()[:1600],errors,flush=True)
            p.screenshot(path=str(shots/"failure.jpg"),quality=70,type="jpeg")
            raise
        finally:
            p.close()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("binary")
    parser.add_argument("shots",type=Path)
    parser.add_argument("--fresh",action="store_true")
    args=parser.parse_args()
    args.shots.mkdir(exist_ok=True,parents=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv("CHROMIUM"),args=["--disable-webgl"])
        print("Chromium",browser.version,flush=True)
        cases=[(390,11071),(768,11072),(1440,11073)] if args.fresh else [(1440,11001)]
        for width,seed in cases:
            with tempfile.TemporaryDirectory() as tmp:
                exercise(args.binary,browser,Path(tmp),args.shots,width,seed)
        browser.close()
