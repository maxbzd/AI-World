#!/usr/bin/env python3
"""Actual R6 HTTP + Chromium. Fresh disposable SQLite saves; no live social accounts or service calls."""
import argparse, contextlib, json, os, socket, subprocess, tempfile, time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from playwright.sync_api import sync_playwright
P=argparse.ArgumentParser()
for name in ["engine","server","chromium","out"]: P.add_argument("--"+name,required=True,type=Path)
P.add_argument("--seed",default=17863,type=int)
args=P.parse_args(); out=args.out.resolve(); out.mkdir(parents=True,exist_ok=True)
ROOT=Path(__file__).resolve().parents[3]; PACK=ROOT/"data/world/kyiv-2019"
def http(base,path,body=None,headers=None):
    req=Request(base+path,data=None if body is None else json.dumps(body).encode(),headers={"Content-Type":"application/json",**(headers or {})})
    try:
        with urlopen(req,timeout=12) as r:return r.status,json.loads(r.read())
    except HTTPError as e:return e.code,json.loads(e.read())
@contextlib.contextmanager
def serve(db):
    with socket.socket() as q:q.bind(("127.0.0.1",0));port=q.getsockname()[1]
    base="http://127.0.0.1:"+str(port)
    with (out/"server.log").open("a") as log:
        proc=subprocess.Popen([str(args.server.resolve()),"--db",str(db),"--pack",str(PACK),"--port",str(port),"--static",str(ROOT/"viewer")],env={**os.environ,"AIWORLD_MIND":"mock"},stdout=log,stderr=log)
        try:
            for _ in range(150):
                try:
                    if http(base,"/api/player")[0]==200:break
                except (TimeoutError,OSError,URLError):pass
                if proc.poll() is not None:raise RuntimeError("server exited")
                time.sleep(.1)
            else:raise TimeoutError("server boot")
            yield base
        finally:proc.terminate();proc.wait(timeout=12)
def launch(db,seed):
    subprocess.run([str(args.engine.resolve()),"new","--db",str(db),"--pack",str(PACK),"--seed",str(seed),"--residents","16"],check=True,stdout=subprocess.DEVNULL)
def check(base):return http(base,"/api/player")[1]
def mode(base,state,m,t=None):return http(base,"/api/player/mode",{"mode":m,"world_id":state["world_id"]},{"x-aiworld-player":t} if t else None)
def action(base,view,kind,req,token=None,**fields):
    return http(base,"/api/player/act",{"world_id":view["world_id"],"request_id":req,"expected_revision":view["revision"],"minute":view["minute"],"action":{"kind":kind,**fields}},{"x-aiworld-player":token} if token else None)
def main():
    report=[];start=time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="r6178-") as tmp, sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=str(args.chromium.resolve()),headless=True,args=["--no-sandbox","--disable-dev-shm-usage","--no-zygote","--disable-gpu"])
        for i,w in enumerate([390,768,1440]):
            seed=args.seed+(i==2);db=Path(tmp)/f"save-{w}.db";launch(db,seed)
            with serve(db) as base:
                initial=check(base);ctx=browser.new_context(viewport={"width":w,"height":900});page=ctx.new_page();err=[];page.on("pageerror",lambda e:err.append(str(e)))
                page.goto(base+"/",wait_until="domcontentloaded");page.locator("#play-open").click();page.locator('a[href="/player.html"]').first.click();page.wait_for_url("**/player.html");page.locator("#panel").wait_for()
                assert not page.locator("#enroll").is_visible() and check(base)["revision"]==initial["revision"]
                page.locator("#god").click();page.wait_for_function("document.querySelector('#mode').textContent.startsWith('Режим Бога')");assert check(base)["revision"]==initial["revision"]
                page.locator("#player").focus();page.keyboard.press("Enter");page.locator("#enroll").wait_for();assert check(base)["revision"]==initial["revision"]
                page.locator("#enroll").click();page.locator("#work").wait_for();after=check(base);actor=after["profile"]["id"];assert after["revision"]==initial["revision"]+1 and "wallet_minor" not in after
                page.locator("#kind").select_option("publish_site");page.locator("#text").fill("Вымышленная мастерская · "+str(seed));page.locator("#submit").click();button=page.get_by_role("button",name="Открыть страницу");button.first.wait_for();before=check(base);button.first.click();page.locator("#site").wait_for();assert str(seed) in page.locator("#body").inner_text()
                assert check(base)["revision"]==before["revision"];overflow=page.evaluate("document.documentElement.scrollWidth>innerWidth");assert not overflow;assert not err,err
                page.screenshot(path=str(out/f"player-{w}.png"),full_page=True)
                page.locator("#observer").click();page.wait_for_function("document.querySelector('#mode').textContent==='Наблюдатель' && !document.querySelector('#panel').hidden");assert not page.locator("#work").is_visible()
                # Expired grant, cross-world ID, cross-origin grant and foreign request kinds are rejected.
                st=check(base);code,g=mode(base,st,"player");assert code==200;t=g["token"]
                assert action(base,st,"post","no-token-test",text="Тест")[0]==403
                assert mode(base,{**st,"world_id":"different"},"player")[0]==409
                assert http(base,"/api/player/mode",{"world_id":st["world_id"],"mode":"player"},{"Origin":"http://localhost:44444"})[0]==403
                assert mode(base,st,"god",t)[0]==200 and action(base,st,"post","old-token-test",t,text="Тест")[0]==403
                assert st["revision"]==check(base)["revision"];ctx.close()
            with serve(db) as base:
                revived=check(base);assert revived["world_id"]!=initial["world_id"] and revived["profile"]["id"]==actor and revived["revision"]==st["revision"]
                assert action(base,revived,"post","old-token-test",t,text="Тест")[0]==403
                code,_=http(base,"/api/run",{"days":2});assert code==200,code
                after=check(base);assert after["minute"]>revived["minute"] and after["revision"]>revived["revision"]
            report.append({"width":w,"seed":seed,"actor":actor,"input_revision":initial["revision"],"after_site":st["revision"],"restart":revived["revision"],"after_absence":after["revision"],"observer_wallet_absent":"wallet_minor" not in before,"overflow":overflow,"browser_errors":err})
        browser.close()
    result={"runs":report,"elapsed_s":round(time.perf_counter()-start,3)};(out/"e2e.json").write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False))
if __name__=="__main__":main()
