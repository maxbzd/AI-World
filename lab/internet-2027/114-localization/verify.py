"""Only synthetic saves created by this lab. Never open player files."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import statistics
import subprocess
import time
import urllib.error
import urllib.request
from playwright.sync_api import sync_playwright, expect


def journal(path):
    with contextlib.closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as c:
        rows = c.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq").fetchall()
        now, = c.execute("SELECT value FROM meta WHERE key='now'").fetchone()
        return now, len(rows), hashlib.sha256(json.dumps(rows).encode()).hexdigest()


def call(url, payload, path="localization", code=200):
    try:
        req = urllib.request.Request(f"{url}/api/{path}", data=json.dumps(payload).encode() if payload is not None else None,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as response:
            assert response.status == code
            if path == "localization":
                assert response.headers["cache-control"] == "no-store"
            return json.load(response)
    except urllib.error.HTTPError as e:
        assert e.code == code, (e.code, e.read()[:150], code)
        return None


def rss(pid):
    path = Path(f"/proc/{pid}/status")
    if path.exists():
        return int(next(s.split()[1] for s in path.read_text().splitlines() if s.startswith("VmHWM:")))


@contextlib.contextmanager
def server(exe, db, ident, mode):
    proc = subprocess.Popen([exe, "serve", db, ident], stdout=subprocess.PIPE, text=True,
                            env={**os.environ, "AIWORLD_MIND": "mock", "AIWORLD_LOCALIZATION": mode})
    try:
        url = proc.stdout.readline().strip()
        assert url.startswith("http://127.0.0.1:"), url
        yield url, proc.pid
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def natural(exe, baseline, output):
    for prev in sorted(baseline.glob("*-A.db")):
        seed = int(prev.stem.split("-")[0])
        proof = json.loads(subprocess.check_output([exe, "natural", prev]))
        expected = journal(prev)
        assert expected[2] == journal(prev.with_name(f"{seed}-AA.db"))[2]
        repeat = None
        variants = {}
        for mode in (["off", "local"] if seed%2 else ["local", "off"]):
            db = output / f"{seed}-{mode}.db"
            shutil.copyfile(prev, db)
            ident = f"r6-{seed}-{mode}"
            with server(exe, db, ident, mode) as (url, pid):
                body = {"world_id": ident, "reader": 1}
                if mode == "local":
                    costs = []
                    for _ in range(11):
                        began = time.perf_counter_ns()
                        a = call(url, body)
                        costs.append((time.perf_counter_ns()-began)//1000)
                        if repeat is not None:
                            assert a == repeat
                        repeat = a
                        assert len(a["rows"]) == proof["posts"]
                    proof["median_us"] = int(statistics.median(costs))
                    for r in a["rows"]:
                        b = call(url, {**body, "translate": dict(r["source"], revision=a["revision"], target="uk")})
                        assert b["amount_minor"] == b["cost_minutes"] == 0
                        assert b["rows"][0]["original"] == r["original"]
                        assert b["rows"][0]["translation"]["status"] == ("unsupported" if r["rule"]=="unknown" else "translated")
                else:
                    call(url, body, code=409)
                assert journal(db) == expected
                began = time.perf_counter_ns()
                call(url, {"days": 1}, "run")
                elapsed = (time.perf_counter_ns()-began)//1000
                variants[mode] = {"us":elapsed,"hwm_kib":rss(pid),"journal":journal(db)}
        assert variants["off"]["journal"] == variants["local"]["journal"]
        assert variants["off"]["journal"][1] > expected[1]
        assert journal(prev) == expected
        print(json.dumps({**proof,"next_day":variants}), flush=True)


def controlled(exe, output, seed):
    db = output / "community.db"
    control = output / "control.db"
    subprocess.run([exe, "prepare", db, str(seed)], check=True)
    subprocess.run([exe, "control", control, str(seed)], check=True)
    ident = f"community-{seed}"
    req = {"world_id":ident}
    expected = journal(db)
    with server(exe, control, "negative", "local") as (url,_):
        assert call(url, {"world_id":"negative"})["rows"] == []
        call(url, req, code=409)
    with server(exe, db, ident, "local") as (url,_):
        all_rows = call(url, req)
        assert len(all_rows["rows"]) == 6 and "Закрита" not in json.dumps(all_rows,ensure_ascii=False)
        post = call(url, dict(req,region="kyiv",language="mixed",query="СевРІНА"))["rows"]
        assert len(post) == 1
        tr = {**post[0]["source"],"target":"pl","revision":all_rows["revision"]}
        body = {**req,"translate":tr}
        reply = call(url,body)
        assert reply["rows"][0]["translation"]["text"] == "Київ · Севріна: Pracownia nie jest otwarta. Cena: 12,45 ₴"
        for key in ("revision","app_id","author","post_id","published_minute","version"):
            call(url,{**req,"translate":{**tr,key:tr[key]+1}},code=409 if key in ("app_id","version","revision") else 404)
        call(url,{**body,"world_id":"other-save"},code=409)
        call(url,{**body,"source":"not public"},code=422)
        call(url,{**req,"query":"x"*513},code=400)
    with server(exe, db, ident, "local") as (url,_):
        assert call(url,body)==reply
        assert call(url,req)==all_rows
    with server(exe, db, ident, "original") as (url,_):
        r = call(url,body)["rows"][0]
        assert r["translation"]=={"status":"unavailable"} and r["original"]==post[0]["original"]
    with server(exe, db, ident, "off") as (url,_):
        assert "localization" not in call(url,None,"world")
        call(url,body,code=409)
    assert expected==journal(db)
    print(json.dumps({"restart":True,"controls":True,"journal":expected}),flush=True)
    return db,ident


def browser_checks(exe, db, ident, output, independent):
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get("AIWORLD_CHROMIUM"),headless=True)
        print(json.dumps({"chromium":browser.version}),flush=True)
        with server(exe,db,ident,"local") as (url,_):
            for width,height in [(390,844),(768,1024),(1440,960)]:
                page=browser.new_page(viewport={"width":width,"height":height},reduced_motion="reduce")
                page.set_default_timeout(5500)
                errors,external=[],[]
                page.on("pageerror",lambda e:errors.append(str(e)))
                def local(route):
                    if route.request.url.startswith(url+"/"):
                        route.continue_()
                    else:
                        external.append(route.request.url)
                        route.abort()
                page.route("**/*",local)
                page.goto(url+"/#/social")
                entry=page.locator("[data-localization]")
                entry.focus()
                page.keyboard.press("Enter")
                dialog=page.locator(".loc114")
                expect(dialog).to_be_visible()
                expect(dialog.locator("[name=query]")).to_be_focused()
                expect(dialog.locator("article")).to_have_count(6)
                assert not dialog.locator("article img").count()
                def select(name,value):
                    dialog.locator(f"[name={name}]").select_option(value)
                select("interface","uk")
                expect(dialog.locator("h2")).to_have_text("Мови й міста")
                select("target","pl")
                select("region","warsaw" if independent else "kyiv")
                select("language","mixed")
                select("reader","2")
                q=dialog.locator("[name=query]")
                q.fill("Łęna" if independent else "Севріна")
                q.press("Enter")
                expect(dialog.locator("article")).to_have_count(1)
                tr=dialog.locator("[data-tr]")
                tr.focus()
                tr.press("Enter")
                result=dialog.locator("[data-result]")
                expect(result).to_contain_text("Pracownia nie jest otwarta")
                expect(result).to_contain_text("003.50 zł" if independent else "12,45 ₴")
                assert dialog.evaluate("d=>d.scrollWidth<=d.clientWidth+1")
                expect(dialog.locator("[data-ability]")).to_contain_text("Навички")
                expect(dialog.locator("[data-ability]")).to_contain_text("#2")
                assert dialog.locator("[data-result] .loc-text").evaluate("""el=>{
                    const text=el.getBoundingClientRect(), d=el.closest('dialog');
                    return text.top>=d.querySelector('header').getBoundingClientRect().bottom-1 &&
                           text.bottom<=d.getBoundingClientRect().bottom+1;
                }""")
                page.screenshot(path=str(output/f"{width}.jpg"),type="jpeg",quality=77)
                tr.press("Enter")
                expect(result).to_be_empty()
                q.fill("незнайдено")
                q.press("Enter")
                expect(dialog.locator("[role=status]")).to_contain_text("Немає збігів")
                q.fill("")
                select("language","ru")
                select("region","warsaw")
                expect(dialog.locator("article")).to_have_count(1)
                tr.click()
                expect(result).to_contain_text("Ціна неоднозначна")
                expect(result.locator(".loc-text")).to_have_count(0)
                # Transport errors and stale responses are deliberate browser-only negative probes.
                path=url+"/api/localization"
                page.route(path,lambda route:route.abort(),times=1)
                select("reader","1")
                expect(dialog.locator("[data-reload]")).to_be_visible()
                dialog.locator("[data-reload]").click()
                expect(dialog.locator("article")).to_have_count(1)
                held=[]
                page.route(path,lambda route:held.append(route),times=1)
                tr.click()
                expect(dialog.locator("[data-cancel]")).to_be_visible()
                page.wait_for_timeout(80)
                assert held
                dialog.locator("[data-cancel]").click()
                held[0].continue_()
                expect(dialog.locator("article")).to_have_count(0)
                dialog.locator("[type=submit]").click()
                expect(dialog.locator("article")).to_have_count(1)
                def stale(route):
                    response=route.fetch()
                    data=response.json()
                    data["world_id"]="other-world"
                    route.fulfill(response=response,json=data)
                page.route(path,stale,times=1)
                tr.click()
                expect(dialog.locator("[data-reload]")).to_be_visible()
                expect(dialog.locator("article")).to_have_count(0)
                page.keyboard.press("Escape")
                expect(dialog).to_have_count(0)
                expect(entry).to_be_focused()
                assert not errors and not external, (errors,external)
                page.close()
                print(json.dumps({"width":width,"keyboard":True,"network_errors_injected":1,
                                  "cancel":True,"stale":True,"external":external,"errors":errors}),flush=True)
        with server(exe,db,ident,"original") as (url,_):
            page=browser.new_page(viewport={"width":768,"height":1024},reduced_motion="reduce")
            page.goto(url+"/#/social")
            page.locator("[data-localization]").click()
            expect(page.locator("[data-ability]")).to_contain_text("Переводчик отключён")
            expect(page.locator("[data-tr]").first).to_be_disabled()
            expect(page.locator("[data-result] .loc-text")).to_have_count(0)
            page.close()
        with server(exe,db,ident,"off") as (url,_):
            page=browser.new_page(reduced_motion="reduce")
            page.goto(url+"/#/social")
            expect(page.locator(".rd-social")).to_be_visible()
            expect(page.locator("[data-localization]")).to_have_count(0)
            page.close()
        browser.close()


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("exe", type=Path)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--baseline", type=Path)
    ap.add_argument("--independent",action="store_true")
    ap.add_argument("--no-ui",action="store_true")
    opt=ap.parse_args()
    opt.folder.mkdir()
    db,ident=controlled(opt.exe,opt.folder,11451 if opt.independent else 11401)
    if not opt.no_ui:
        stamp=journal(db)
        browser_checks(opt.exe,db,ident,opt.folder,opt.independent)
        assert journal(db)==stamp
    if opt.baseline:
        natural(opt.exe,opt.baseline,opt.folder)
