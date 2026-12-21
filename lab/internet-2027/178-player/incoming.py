#!/usr/bin/env python3
"""Run after AIWORLD_178_INCOMING_FIXTURE=/new/path cargo test ... ordinary_incoming.
Never accepts a real save: both expected fictional messages are asserted."""
import json,os
from pathlib import Path
from playwright.sync_api import sync_playwright
from e2e import args,out,serve,http,mode
private="Вымышленное личное письмо про зелёную обсерваторию"
ordinary="Открытая контрольная записка о макете маяка"
def main():
    fixture=Path(os.environ["AIWORLD_178_INCOMING_FIXTURE"])
    assert fixture.is_file()
    runs=[]
    for iteration in range(2):
        with serve(fixture) as base, sync_playwright() as pw:
            public=http(base,"/api/player")[1]
            hero=public["profile"]["id"]
            _,g=mode(base,public,"player")
            code,own=http(base,"/api/player",headers={"x-aiworld-player":g["token"]});assert code==200
            msgs=[m for m in own["inbox"] if m["text"]==private]
            assert len(msgs)==1
            sender=msgs[0]["from"];other=next(x["id"] for x in own["contacts"] if x["id"]!=sender)
            routes=["/api/world","/api/player","/api/events?after=0&limit=1000",*[f"/api/resident/{x}" for x in [hero,sender,other]]]
            for path in routes:
                status,v=http(base,path);assert status==200,path
                shown=json.dumps(v,ensure_ascii=False)
                assert private not in shown,path
                if path.startswith("/api/events") or path==f"/api/resident/{other}":assert ordinary in shown,path
            browser=pw.chromium.launch(executable_path=str(args.chromium.resolve()),args=["--no-sandbox","--disable-dev-shm-usage","--no-zygote","--disable-gpu"])
            page=browser.new_page(viewport={"width":1040,"height":900});errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(base+"/",wait_until="domcontentloaded");page.locator("#play-open").click();page.get_by_role("link",name="Мой герой").click();page.locator("#player").click();page.locator("#work").wait_for()
            assert private in page.locator("#mail").inner_text()
            if iteration==0:page.screenshot(path=str(out/"incoming.png"),full_page=True)
            page.locator("#observer").click();page.wait_for_function("document.querySelector('#mode').textContent==='Наблюдатель'")
            assert not page.locator("#mail").is_visible() and not errors
            browser.close()
            runs.append({"run":iteration+1,"hero":hero,"sender":sender,"third_resident":other,"private_letters":len(msgs),"public_routes_without_body":len(routes),"ordinary_control_visible":True,"revision":own["revision"]})
    assert runs[0]["revision"]==runs[1]["revision"]
    report={"fixture_seed":178117,"native_message":True,"checks":runs}
    (out/"incoming.json").write_text(json.dumps(report,ensure_ascii=False,indent=2));print(report)
if __name__=="__main__":main()
