"""Smoke test a local native Desktop viewer. Only local synthetic profiles and local traffic."""
import argparse,hashlib,json,tempfile,urllib.parse
from pathlib import Path
from playwright.sync_api import sync_playwright
from native import desktop,rows
from citycheck import demand

def replay(app,source,chromium,seed,out,first="kyiv"):
    out.mkdir(parents=True,exist_ok=True);steps=[];errors=[];blocked=[]
    names={"kyiv":"Киев","warsaw":"Варшава"};second=next(c for c in names if c!=first)
    with tempfile.TemporaryDirectory(prefix="citycheck163-browser-") as tmp,desktop(app,source,Path(tmp)) as (origin,api),sync_playwright() as pw:
        world=api("/app/api/worlds",dict(name=f"Вымышленный город {seed}",residents=24,seed=seed))
        demand(world["opened"],"world not open")
        db=Path(tmp)/"worlds"/world["id"]/"world.db";before=rows(db)
        browser=pw.chromium.launch(executable_path=str(chromium),headless=True,args=["--use-angle=swiftshader","--enable-unsafe-swiftshader","--disable-dev-shm-usage"])
        try:
            for w in [390,768,1440]:
                ctx=browser.new_context(viewport={"width":w,"height":800},device_scale_factor=1,service_workers="block",reduced_motion="reduce")
                def local(route):
                    url=route.request.url
                    if urllib.parse.urlsplit(url).scheme in {"http","https"} and not url.startswith(origin+"/"):blocked.append(urllib.parse.urlsplit(url).netloc);route.abort()
                    else:route.continue_()
                ctx.route("**/*",local)
                try:
                    pg=ctx.new_page();pg.set_default_timeout(25000);pg.on("pageerror",lambda e:errors.append(str(e)[:220]))
                    pg.goto(origin+"/#/world?city="+first,wait_until="domcontentloaded")
                    for city in [first,second]:
                        btn=pg.locator("#wd-cities [data-id="+city+"]");btn.focus();btn.press("Enter")
                        pg.wait_for_function("id=>document.querySelector('#wd-cities [data-id='+id+']')?.getAttribute('aria-pressed') === 'true'",arg=city)
                        frame=pg.frame_locator("#wd-frame")
                        frame.locator("#cityName").get_by_text(names[city],exact=True).wait_for(state="attached")
                        atlas=frame.locator("#atlas");atlas.focus();atlas.press("Enter")
                        map_=frame.locator("#map");map_.wait_for(state="visible")
                        dims=frame.locator("#city").evaluate("c => ({width:c.width,height:c.height,label:c.getAttribute('aria-label')})")
                        demand(dims["width"]>0 and dims["height"]>0 and names[city] in dims["label"],"wrong canvas")
                        fn=f"{seed}-{w}-{city}.jpg";pg.screenshot(path=str(out/fn),type="jpeg",quality=60,timeout=25000)
                        steps.append({"width":w,"city":city,"map_visible":True,"canvas":dims,"image":fn,"sha256":hashlib.sha256((out/fn).read_bytes()).hexdigest()})
                    # City filters use replaceState by contract. Back across a real page jump
                    # should restore the selected city; do not fabricate a city-switch history.
                    planet=pg.locator("#wd-planet");planet.focus();planet.press("Enter")
                    pg.wait_for_url("**/#/planet*");pg.go_back(wait_until="commit")
                    pg.wait_for_function("id=>document.querySelector('#wd-cities [data-id='+id+']')?.getAttribute('aria-pressed')==='true'",arg=second)
                    pg.goto(origin+"/#/world?city=citycheck_missing",wait_until="domcontentloaded")
                    pg.locator("#wd-status").get_by_text("нет 3D-модели",exact=False).wait_for()
                    demand(not pg.locator("#wd-frame").is_visible(),"fallback silently reused")
                finally:ctx.close()
        finally:browser.close()
        demand(rows(db)==before,"view wrote journal")
    return {"seed":seed,"scope":"isolated #160 desktop, base 3D viewer; not a combined city","steps":steps,"unknown_city_rejected":True,"observer_journal_unchanged":True,"external_blocked":blocked,"page_errors":errors}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--app",type=Path,required=True);p.add_argument("--source",type=Path,required=True);p.add_argument("--chromium",type=Path,required=True);p.add_argument("--seed",type=int,default=16301);p.add_argument("--out",type=Path,required=True);p.add_argument("--first",choices=["kyiv","warsaw"],default="kyiv");a=p.parse_args()
    print(json.dumps(replay(a.app.resolve(),a.source.resolve(),a.chromium.resolve(),a.seed,a.out,a.first),ensure_ascii=False,indent=2))

