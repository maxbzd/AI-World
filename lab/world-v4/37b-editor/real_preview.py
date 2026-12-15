"""Real Qwen response, replayed into a new R6 UI. Do not accept the flawed card."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from experiment import studio, digest, tools
from guided import case,schema
from replay import DATA,lines

def run(exe,shots):
    with studio(exe) as app, sync_playwright() as pw:
        chrome=pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"),args=["--disable-dev-shm-usage"])
        page=chrome.new_page(viewport={"width":1440,"height":1060},reduced_motion="reduce")
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.set_default_timeout(20000)
        for index,notice in [(1,"равны нулю"),(2,"увлечение работой"),(3,"место жительства")]:
            key=f"Q{index+1:02}"
            row=next(x for x in lines(DATA/"guided.jsonl") if (x["id"],x["arm"])==(key,"G"))
            assert row["finish"]=="stop"
            app.model.sent=[]
            app.model.reply=lambda _:row
            page.goto(app.ui)
            page.locator("[data-do=create]").click()
            panel=page.locator("dialog[open]")
            panel.locator("[data-model=create]").select_option(app.models[tools.SECOND])
            panel.locator("[data-verified]").check()
            panel.get_by_label("Описание нового героя").fill(case(index)["message"])
            panel.locator("[data-tool=draft-model]").click()
            expect(panel.locator("article strong")).to_have_text(case(index)["expected"]["name"])
            assert len(app.model.sent)==1
            raw=app.model.sent[0]
            assert raw["model"]==tools.SECOND
            ctx=json.loads(raw["messages"][1]["content"])
            raw.update(model="studio-q3",seed=370800+index,max_tokens=1800)
            raw["response_format"]={"type":"json_schema","json_schema":{
                "name":"character","strict":True,"schema":schema(ctx)}}
            assert digest(raw)==row["input_hash"]
            expect(panel.locator("aside.st-dispute")).to_contain_text(notice)
            expect(panel.locator("[data-tool=draft-add]")).to_be_disabled()
            if shots and index==1:
                shots.mkdir(exist_ok=True,parents=True)
                page.screenshot(path=shots/"qwen.jpg",quality=87,animations="disabled")
            panel.locator("[data-tool=draft-discard]").click()
            assert not panel.locator("[data-tool=draft-add]").count()
            assert not errors,errors
        chrome.close()
        print("Q02–04/G: authentic local outputs; body, goals and city flagged; all additions blocked and discarded")

if __name__=="__main__":
    p=ArgumentParser()
    p.add_argument("exe",type=Path)
    p.add_argument("--shots",type=Path)
    a=p.parse_args()
    run(a.exe,a.shots)
