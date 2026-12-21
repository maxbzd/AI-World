#!/usr/bin/env python3
"""Live financial and privacy journey, including simultaneous duplicate UI-level requests.
Same CLI arguments as e2e.py. No fabricated HTTP responses and no real accounts."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from playwright.sync_api import sync_playwright
from e2e import args, out, http, launch, serve, check, mode, action
import json
def main():
    with TemporaryDirectory(prefix="player178-journey-") as td:
        db=Path(td)/"world.db";seed=args.seed;launch(db,seed)
        with serve(db) as base, sync_playwright() as pw:
            b=pw.chromium.launch(executable_path=str(args.chromium.resolve()),args=["--no-sandbox","--disable-dev-shm-usage","--no-zygote","--disable-gpu"])
            p=b.new_page(viewport={"width":1040,"height":920});p.goto(base+"/",wait_until="domcontentloaded")
            p.locator("#play-open").click();p.get_by_role("link",name="Мой герой").click();p.locator("#player").click();p.locator("#enroll").click();p.locator("#work").wait_for()
            def advance():
                assert http(base,"/api/run",{"days":1})[0]==200
                p.locator("#refresh").click();p.wait_for_function("document.querySelector('#status').textContent==='Данные мира обновлены.'")
            def submit(kind,text=None,to=None,category=None):
                p.locator("#kind").select_option(kind)
                if text:p.locator("#text").fill(text)
                if to:p.locator("#to").select_option(str(to))
                if category:p.locator("#category").select_option(category)
                with p.expect_response(lambda r:r.url.endswith("/api/player/act")) as response:
                    p.locator("#submit").click()
                v=response.value.json();assert response.value.status==200,v
                p.wait_for_function("document.querySelector('#submit').disabled===false")
                return v
            a=submit("post","Кружок иллюстраторов вымышленного города");assert a["accepted"] and len(a["event_refs"])==1
            advance()
            private="Тестовый закрытый разговор семени "+str(seed);targets=p.locator("#to option").evaluate_all("(xs)=>xs.map(x=>Number(x.value))");dm=None
            for target in targets:
                dm=submit("message",private,to=target)
                if dm["accepted"]:break
            assert dm and dm["accepted"];assert private in p.locator("#mail").inner_text()
            for path in ["/api/world","/api/events?after=0&limit=1000","/api/resident/"+str(target),"/api/resident/"+str(dm["actor"]),"/api/player"]:
                code,view=http(base,path);assert code==200 and private not in json.dumps(view,ensure_ascii=False),path
            advance()
            cat="books_purchase";buy=submit("order",category=cat);assert buy["accepted"] and buy["delta_minor"]<0,buy
            advance()
            site=submit("publish_site","Локальная страница городской мастерской");assert site["accepted"];p.get_by_role("button",name="Открыть страницу").first.click();p.locator("#site").wait_for()
            snap=check(base)["revision"];p.locator("#close").click();assert check(base)["revision"]==snap
            p.screenshot(path=str(out/"journey.png"),full_page=True)
            advance()
            # Separate host-level concurrency check after closing the browser. No fake balances.
            b.close();st=check(base);code,m=mode(base,st,"player");assert code==200;t=m["token"];h={"x-aiworld-player":t};wallet=http(base,"/api/player",headers=h)[1]["wallet_minor"]
            def same(_):return action(base,st,"order","pair-duplicate-order",t,category=cat,tier="standard")
            with ThreadPoolExecutor(max_workers=2) as pool: twins=list(pool.map(same,[1,2]))
            assert twins[0]==twins[1] and twins[0][0]==200 and twins[0][1]["accepted"],twins
            final=http(base,"/api/player",headers=h)[1];assert final["revision"]==st["revision"]+1 and final["wallet_minor"]-wallet==twins[0][1]["delta_minor"]
            report={"seed":seed,"actor":a["actor"],"public_post_seq":a["event_refs"][0],"private_message_seq":dm["event_refs"][0],"checked_redacted_projections":5,"order_seq":buy["event_refs"][0],"order_delta_minor":buy["delta_minor"],"page_seq":site["event_refs"][0],"concurrent_requests":2,"unique_charge":1,"concurrent_delta_minor":twins[0][1]["delta_minor"]}
            print(json.dumps(report));(out/"journey.json").write_text(json.dumps(report,indent=2))
if __name__=="__main__":main()
