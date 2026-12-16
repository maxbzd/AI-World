"""Black-box R6 check with a new temporary profile; never opens a user's session."""
import argparse, contextlib, json, os, socket, subprocess, tempfile, time
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import sync_playwright

@contextlib.contextmanager
def host(binary, directory, enabled, joint):
    with socket.socket() as s:
        s.bind(("127.0.0.1",0))
        port=s.getsockname()[1]
    base=f"http://127.0.0.1:{port}"
    p=subprocess.Popen([binary,"--no-browser","--data",directory,"--port",str(port)],
        env=dict(os.environ,AIWORLD_HOME=str(Path.cwd()),AIWORLD_SOCIAL="OFF",
            AIWORLD_TEMPLATES=str(int(enabled)),AIWORLD_BUILDER=str(int(joint))),
        stdout=subprocess.DEVNULL)
    try:
        for _ in range(150):
            assert p.poll() is None,"Desktop failed"
            try:
                with urlopen(base+"/app/api/state",timeout=1):
                    break
            except OSError:
                time.sleep(.1)
        else:
            raise TimeoutError("Desktop not listening")
        yield base
    finally:
        p.terminate()
        p.wait(timeout=10)

def call(p,base,url,data=None):
    r=(p.request.get(base+url) if data is None else
       p.request.post(base+url,data=data,headers={"X-AIWorld":"1"}))
    assert r.ok,(url,r.status,r.text()[:120])
    return r.json()

def run(browser,opts,width,seed):
    with tempfile.TemporaryDirectory() as directory:
        p=browser.new_page(viewport={"width":width,"height":900},reduced_motion="reduce",locale="ru")
        p.set_default_timeout(9000)
        errors,remote=[],[]
        p.on("pageerror",lambda e:errors.append(str(e)))
        p.on("request",lambda r:remote.append(r.url) if r.url.startswith("http") and not r.url.startswith("http://127.0.0.1:") else None)
        def enter(name):
            p.get_by_role("button",name=name,exact=True).press("Enter")
        def shot(name):
            p.evaluate("document.fonts.ready")
            p.evaluate("Promise.all([...document.images].map(i=>i.decode()))")
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            assert p.evaluate("[...document.querySelectorAll('article img')].every(i=>i.naturalWidth>0 && i.alt)")
            if opts.shots:
                opts.shots.mkdir(exist_ok=True,parents=True)
                p.screenshot(path=opts.shots/f"{width}-{name}.jpg",full_page=True,quality=75)
        with host(opts.binary,directory,True,opts.joint) as base:
            def revision():
                return call(p,base,"/api/events?limit=5")["head_seq"]
            # The failed 103101 world had 150 inhabitants; both #12 and #26 must exist.
            size=150 if opts.cards and width==390 else 24
            save=call(p,base,"/app/api/worlds",dict(name=f"Сайт {seed}",seed=seed,residents=size))
            assert save["opened"]
            world=save["id"]
            state=call(p,base,"/api/world")
            assert state.get("templates")
            actor=next(r["id"] for r in state["residents"] if r["age"]>=18)
            if opts.cards and width==390:
                assert seed==103101
                actor=12
                assert {12,26}<={r["id"] for r in state["residents"]}
                for who in (12,26):
                    r=p.request.post(base+"/api/templates",data={"world_id":world,"goals":[]},
                        headers={"X-AIWorld":"1","X-Builder-Actor":str(who)})
                    assert r.ok and r.json()["proposal"]["cards"]
            start=revision()
            p.goto(base+f"/#/people?r={actor}")
            p.get_by_role("link",name="Замысел сайта").press("Enter")
            p.locator("article").wait_for()
            if opts.cards and width==390:
                p.get_by_text("Готовые короткие подписи",exact=False).wait_for()
            auto=p.locator("article h2").inner_text()
            if width==1440:
                shot("resident")
            enter("Собрать")
            p.get_by_text("Выберите разделы", exact=False).wait_for()
            assert not p.locator("article").count()
            # Hold the first response, cancel the preview via keyboard, then release.
            delayed=[]
            p.route("**/api/templates", lambda route:delayed.append(route),times=1)
            enter("Выбор жителя")
            enter("Отменить загрузку")
            for _ in range(40):
                if delayed:break
                p.wait_for_timeout(50)
            assert delayed
            route=delayed[0]
            route.fulfill(response=route.fetch())
            p.wait_for_timeout(120)
            assert not p.locator("article").count()
            p.get_by_label("Клуб").press("Space")
            p.get_by_label("Портфолио").press("Space")
            enter("Собрать")
            p.locator("article").wait_for()
            p.locator("summary").last.press("Enter")
            assert p.locator("details[open] p").inner_text()
            assert p.locator("article .contacts").count()==1
            title=p.locator("article h2").inner_text()
            assert start==revision()
            if width!=1440:shot("club")
            mismatch=p.request.post(base+"/api/templates",data={"world_id":world+"x","goals":[]},
                headers={"X-AIWorld":"1","X-Builder-Actor":str(actor)})
            assert mismatch.status==409
            wrong_headers=p.request.post(base+"/api/templates",data={"world_id":world,"goals":[]})
            assert wrong_headers.status==403
            if width==390:
                second=call(p,base,"/app/api/worlds",dict(name="Другой мир",seed=seed+10000,residents=24))
                assert second["opened"] and second["id"]!=world
                p.get_by_text("Нет доступа к прежнему миру",exact=False).wait_for()
                assert not p.locator("article").count()
                assert not p.get_by_role("button",name="Сохранить в игре").count()
                call(p,base,f"/app/api/worlds/{world}/open",{})
                enter("Собрать")
                p.locator("article").wait_for()
                assert p.locator("article h2").inner_text()==title and start==revision()
            if opts.joint:
                enter("Сохранить в игре")
                enter("Отмена")
                assert start==revision()
                # Lose the first reply *after* the real server commits.
                def dropped(route):
                    real=route.fetch()
                    assert real.ok and real.json()["accepted"]
                    route.abort()
                p.route("**/api/builder",dropped,times=1)
                enter("Сохранить в игре")
                enter("Создать черновик")
                enter("Повторить запрос")
                p.get_by_role("link",name="Перейти к страницам").press("Enter")
                assert revision()==start+1
                enter("Редактор · режим Бога за №"+str(actor))
                enter("Править")
                assert p.locator("article h2").inner_text()==title
                enter("Опубликовать")
                enter("Подтвердить")
                p.get_by_text("Записано · событие",exact=False).first.wait_for()
                assert revision()==start+2
                page=start+1
                ref=f"/builder.html?world_id={world}&site_id={page}&page_id={page}&version=1"
                p.goto(base+ref)
                p.locator("article.publication").wait_for()
                assert p.locator("article h2").inner_text()==title
                p.locator("summary").first.press("Enter")
                if width==768:shot("published")
            else:
                assert not p.get_by_role("button",name="Сохранить в игре").count()
                p.get_by_role("link",name="В мир",exact=False).press("Enter")
                p.get_by_role("link",name="Замысел сайта").wait_for()
                assert start==revision()
        with host(opts.binary,directory,False,opts.joint) as base:
            call(p,base,f"/app/api/worlds/{world}/open",{})
            assert not call(p,base,"/api/world").get("templates")
            r=p.request.post(base+"/api/templates",data={"world_id":world,"goals":[]},
                headers={"X-AIWorld":"1","X-Builder-Actor":str(actor)})
            assert r.status==404
            if opts.joint:
                p.goto(base+ref)
                p.locator("article.publication").wait_for()
                assert p.locator("article h2").inner_text()==title
            else:
                p.goto(base+f"/templates.html?world_id={world}&actor={actor}")
                p.get_by_role("button",name="Повторить",exact=True).wait_for()
                assert not p.locator("article").count()
        p.close()
        assert not errors and not remote,(errors,remote)
        print(json.dumps(dict(seed=seed,width=width,chromium=browser.version,actor=actor,auto=auto,
              chosen=title,off="404",joint=opts.joint,delta=2 if opts.joint else 0,
              external=len(remote),script_errors=len(errors)),ensure_ascii=False),flush=True)

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("binary",type=Path)
    ap.add_argument("--seed",type=int,default=103001)
    ap.add_argument("--joint",action="store_true")
    ap.add_argument("--cards",action="store_true")
    ap.add_argument("--shots",type=Path)
    opts=ap.parse_args()
    if not __debug__:raise SystemExit("checks require Python assertions")
    with sync_playwright() as pw:
        with pw.chromium.launch(executable_path=os.getenv("CHROMIUM"),headless=True) as browser:
            for i,width in enumerate([390,768,1440]):
                run(browser,opts,width,opts.seed+i)
