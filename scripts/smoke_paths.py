"""Check comparison and observation in Chromium against a disposable app profile."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import socket
import subprocess
import sys
import tempfile
import time


def verify(page, base):
    def post(path, **body):
        r = page.request.post(base + path, data=body, headers={"X-AIWorld": "1"})
        assert r.ok, r.text()
        return r.json()

    world = post("/app/api/worlds", name="Оригинал", residents=20, seed=2019, studio=True)["id"]
    route = "/app/api/studio/" + world
    draft = post(route+"/prepare", offline=True)
    draft["people"][0]["name"] = "Анна"
    post(route+"/start", people=draft["people"], revision=draft["revision"], photos={})
    post("/app/api/worlds/"+world+"/duplicate", name="Ветка", reseed=True)
    post("/api/god", targets=[1], ops=[dict(op="rename", name="Элина"),dict(op="observe",enabled=True)])
    page.goto(base+"/menu/#worlds")
    page.click(".paths summary")
    page.fill(".paths input", "Анна")
    page.wait_for_selector(".path-line")
    sheet = page.locator(".path-sheet")
    assert all(name in sheet.inner_text() for name in ("Анна","Элина"))
    page.click(".paths-controls button")
    page.wait_for_selector(".path-line")
    page.locator(".paths [aria-label='Фильтр судеб']").select_option("changed")
    assert page.locator(".path-list button").count()==1
    page.goto(base+"/#/overview")
    city = page.locator(".place-tile").first
    chosen = city.get_attribute("data-place")
    city.click()
    assert page.input_value("#pp-city")==chosen
    page.goto(base+"/#/overview?r=1")
    page.click("[data-tab=observe]")
    page.wait_for_selector(".convictions")
    assert page.locator(".convictions article").count()==3
    page.click("[data-tab=turn]")
    page.click("[data-first=book]")
    page.select_option("[data-pick=activity]","practice")
    page.select_option("[data-pick=subject]","marketing")
    page.click(".lab summary")
    assert page.locator(".lab-choices button").count()==6
    page.click(".lab [data-first=video]")
    assert page.input_value("[data-pick=activity]")=="video"
    assert page.input_value("[data-pick=subject]")=="marketing"
    page.click(".lab [data-first=practice]")
    page.click("[data-turn=model]")
    page.wait_for_selector('[data-turn=model][aria-checked=true]:enabled')
    assert page.request.get(base+"/api/resident/1").json()["personal"]["study_model"]
    assert not page.request.get(base+"/api/resident/2").json()["personal"]["study_model"]
    page.click("[data-turn=save]")
    page.wait_for_selector("[data-turn=cancel]")
    page.click("[data-turn=cancel]")
    page.wait_for_selector("[data-turn=cancel]",state="detached")
    page.click("[data-turn=play]")
    page.locator(".turn-note").filter(has_text="Ваш прошлый ход").wait_for(timeout=30000)
    personal=page.request.get(base+"/api/resident/1").json()["personal"]
    assert personal["last"]["subject"]=="marketing" and personal["pending"] is None
    assert len(personal["skills"])==92
    assert personal["study_model"] and personal["last"]["activity"]=="practice"
    assert all(len(x["forecast"])==6 for x in personal["skills"])
    assert all(0<=y["probability"]<=1 and isinstance(y["gain"],float)
               for x in personal["skills"] for y in x["forecast"].values())
    assert page.locator(".lab-choices").get_by_text("Опыт ≈",exact=False).count()==6
    if not page.locator(".lab").evaluate("n=>n.open"):
        page.click(".lab summary")
    page.set_viewport_size({"width":390, "height":844})
    assert page.locator(".turn-panel").evaluate("n=>n.scrollWidth<=n.clientWidth")
    assert page.locator(".lab").evaluate("n=>n.scrollWidth<=n.clientWidth")
    page.click("[data-turn=model]")
    page.wait_for_selector('[data-turn=model][aria-checked=false]:enabled')
    page.click('[data-keep="skills"] > summary')
    page.fill("[data-skill-search]","ПЕРЕГОВОРЫ")
    assert page.locator("[data-skill-group] [data-key]:visible").count()==1
    page.click('[data-skill-group] [data-key="negotiation"]')
    assert page.input_value("[data-pick=subject]")=="negotiation"
    page.click("[data-first=invite]")
    page.select_option("[data-pick=activity]","message")
    page.fill("[data-pick=text]","Привет! Как дела?")
    page.click("[data-turn=save]")
    page.wait_for_selector("[data-turn=cancel]")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as data, sync_playwright() as pw:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port=sock.getsockname()[1]
        base=f"http://127.0.0.1:{port}"
        Path(data,"settings.json").write_text('{"check_updates":false}')
        proc=subprocess.Popen([sys.argv[1],"--data",data,"--port",str(port),"--no-browser"])
        try:
            browser=pw.chromium.launch(**({"executable_path":sys.argv[2]} if len(sys.argv)>2 else {}))
            page=browser.new_page()
            page.set_default_timeout(10000)
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            for _ in range(50):
                try:
                    if page.request.get(base+"/app/api/ping").ok:
                        break
                except Exception:
                    time.sleep(.15)
            verify(page,base)
            assert not errors,errors
            print("Paths, filters, beliefs and player turn OK")
        finally:
            proc.terminate()
            proc.wait()
