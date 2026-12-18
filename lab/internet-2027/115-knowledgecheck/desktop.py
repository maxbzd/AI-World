"""User's opt-in route. Isolated fixture profile; local server and static inspector only."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import Request, urlopen
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, expect


@contextmanager
def launch(binary, root, profile):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    env={k:v for k,v in os.environ.items() if not k.startswith("AIWORLD")}
    env["AIWORLD_HOME"]=str(root)
    host=f"http://127.0.0.1:{port}"
    def api(path,data=None):
        headers={"Content-Type":"application/json","X-AIWorld":"1"}
        req=Request(host+path,None if data is None else json.dumps(data).encode(),headers)
        with urlopen(req,timeout=10) as response:
            return json.load(response)
    proc=subprocess.Popen([binary,"--no-browser","--session-settings","--port",str(port),
                           "--data",profile],env=env,stdout=subprocess.DEVNULL)
    try:
        for _ in range(150):
            try:
                api('/app/api/state')
                break
            except OSError:
                if proc.poll() is not None:
                    raise RuntimeError("Desktop failed")
                time.sleep(.1)
        else:
            raise TimeoutError()
        yield host,api
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def main(binary, root, sample):
    with tempfile.TemporaryDirectory() as tmp, launch(binary,root,tmp) as (host,api):
        # Fresh profiles default to API models; the local no-key demo is the intended fixture.
        settings=api('/app/api/settings',{"mode":"mock","check_updates":False})
        assert settings["mode"]=="mock" and settings["check_updates"] is False
        save=api('/app/api/worlds',{"name":"Проверка оснований","residents":32,
                                    "seed":int(sample.name),"studio":False})
        assert save["opened"], save
        def state():
            w=api("/api/world")
            return [w["world_id"],w["now_minutes"],w["digest"],
                    api("/api/events?limit=1")["head_seq"],sum(round(r["cash_uah"]*100) for r in w["residents"])]
        before=state()
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM'),args=['--no-sandbox','--disable-dev-shm-usage'])
            try:
                for width in (390,768,1440):
                    c=browser.new_context(viewport={"width":width,"height":900})
                    c.route("**/*",lambda r:r.continue_() if urlsplit(r.request.url).hostname in (None,"127.0.0.1") else r.abort())
                    page=c.new_page()
                    errors=[]
                    c.on('page',lambda tab:tab.on('pageerror',lambda e:errors.append(str(e))))
                    page.on('pageerror',lambda e:errors.append(str(e)))
                    link=page.locator('[data-knowledgecheck]')
                    page.goto(host+'/#/social')
                    expect(page.locator('#sx-q')).to_be_visible()
                    expect(link).to_have_count(0)
                    page.goto(host+'/#/social?knowledgecheck=1')
                    expect(link).to_be_visible()
                    link.focus()
                    with c.expect_page(timeout=5000) as next_page:
                        page.keyboard.press('Enter')
                    tab=next_page.value
                    expect(tab.locator('#guide')).to_be_visible()
                    assert not tab.evaluate('!!window.opener')
                    tab.locator('#file').set_input_files(sample/'owner.json')
                    tab.locator('#private').click(timeout=4000)
                    expect(tab.locator('#rows')).to_contain_text("Индекс 75/100")
                    assert not errors,errors
                    tab.close()
                    expect(link).to_be_visible()
                    assert before==state()
                    print(json.dumps({"width":width,"browser":browser.version,"base":hashlib.sha256(binary.read_bytes()).hexdigest(),
                              "source_world":before,"offline_world":json.loads((sample/'owner.json').read_bytes())["world_id"],
                              "opener":False,"unchanged":True,"errors":errors}),flush=True)
                    c.close()
            finally:
                browser.close()


if __name__ == "__main__":
    assert __debug__
    main(*(Path(x).resolve() for x in sys.argv[1:]))
