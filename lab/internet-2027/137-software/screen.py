"""Real loopback R6; a new disposable synthetic world, no external model calls."""
import argparse, json, os, socket, subprocess, tempfile, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

def main():
    p=argparse.ArgumentParser();p.add_argument("desktop",type=Path);p.add_argument("output",type=Path);a=p.parse_args()
    out=a.output.resolve();out.mkdir(parents=True,exist_ok=True);root=Path(__file__).resolve().parents[3]
    with tempfile.TemporaryDirectory(prefix="software137-") as data, sync_playwright() as pw:
        with socket.socket() as sock: sock.bind(("127.0.0.1",0)); port=sock.getsockname()[1]
        base=f"http://127.0.0.1:{port}"
        def api(route,payload=None):
            headers={"Content-Type":"application/json","X-AIWorld":"1"} if payload is not None else {}
            req=urllib.request.Request(base+"/app/api/"+route,data=None if payload is None else json.dumps(payload).encode(),headers=headers)
            with urllib.request.urlopen(req,timeout=15) as res: return json.load(res)
        proc=subprocess.Popen([a.desktop.resolve(),"--session-settings","--no-browser","--port",str(port),"--data",data],cwd=root,
            env=dict(os.environ,AIWORLD_HOME=str(root)),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(160):
                try: api("worlds");break
                except OSError: time.sleep(.15)
            api("settings",{"mode":"mock","check_updates":False})
            world=api("worlds",{"name":"Проверка №137","residents":12,"seed":137012,"open":False})["id"]
            br=pw.chromium.launch(executable_path=os.getenv("CHROMIUM","/usr/bin/chromium"),headless=True,args=["--disable-gpu"])
            page=br.new_page(viewport={"width":768,"height":920});errors=[];page.on("pageerror",lambda ex:errors.append(str(ex)))
            page.goto(base+"/menu/#worlds");page.locator('[data-id="'+world+'"] summary').click()
            page.get_by_role("button",name="Мастерская программ").click()
            expect(page.locator("#content")).to_contain_text("Пока нет проектов")
            page.locator("#field-title").fill("Тестовая мастерская");page.locator("#commit").focus();page.keyboard.press("Enter")
            expect(page.locator("#content")).to_contain_text("Тестовая мастерская")
            for width in (390,768,1440):
                page.set_viewport_size({"width":width,"height":900})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),width
                page.screenshot(path=out/f"workshop-{width}.png")
            page.locator("#actor").fill("2");expect(page.locator("#content")).to_be_empty();expect(page.locator("#field-title")).to_have_value("")
            page.locator("#refresh").click();expect(page.locator("#content")).to_contain_text("Пока нет проектов")
            assert "Тестовая мастерская" not in page.locator("#content").inner_text()
            page.locator("#actor").fill("4294967295");page.locator("#refresh").click()
            expect(page.locator("#status")).to_contain_text("resident unavailable")
            page.get_by_role("link",name="Мои миры").click();expect(page.locator('[data-id="'+world+'"]')).to_be_visible()
            assert not errors,errors
            print(json.dumps({"menu":True,"private_switch":True,"keyboard":True,"back":True,"viewports":[390,768,1440],"js_errors":errors}))
            br.close()
        finally:
            proc.terminate();proc.wait(timeout=20)
if __name__=="__main__":main()
