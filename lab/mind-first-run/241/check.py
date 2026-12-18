"""Real, loopback-only Linux Desktop + Chromium + read-only SQLite witness. Synthetic profiles."""
import argparse, hashlib, importlib.util, json, os, sqlite3, subprocess, tempfile
from contextlib import closing
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler
from playwright.sync_api import sync_playwright, expect

BASE="0c489d9a5208e2b533baa528bb492a052d0966ab"
MONEY="eaa11d08dfc8d720d1219d7a4319d592c604e6a3"
HERE=Path(__file__).resolve().parent
def module(tmp):
    rel="lab/internet-2027/196-money/desktop.py"
    oid=subprocess.check_output(["git","rev-parse",f"{MONEY}:{rel}"],text=True).strip()
    assert oid=="a5e541b7ed380be1496395bd2275098391968f8f"
    f=tmp/rel;f.parent.mkdir(parents=True);f.write_bytes(subprocess.check_output(["git","cat-file","blob",oid]))
    spec=importlib.util.spec_from_file_location("world241_desktop",f);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m.Desktop
def call(app,path,body=None,view=None,expected=200):
    headers={"X-AIWorld":"1","Content-Type":"application/json"}
    if view:headers["X-AIWorld-View"]=view
    data=None if body is None else json.dumps(body).encode()
    req=Request(app.url+path,data=data,headers=headers)
    try:r=build_opener(ProxyHandler({})).open(req,timeout=25)
    except HTTPError as e:r=e
    with r:
        raw=r.read();assert r.status==expected,(path,r.status,expected,raw[:250])
        try:payload=json.loads(raw)
        except ValueError:payload=raw.decode()
        return payload,r.headers.get("X-AIWorld-View")
def sql(app,wid):
    with closing(sqlite3.connect(app.db(wid).as_uri()+"?mode=ro",uri=True)) as c:
        return [row[0] for row in c.execute("SELECT seq FROM events WHERE kind='god' ORDER BY seq")],c.execute("SELECT count(*) FROM meta WHERE key LIKE 'god-confirm:%'").fetchone()[0]
def money(app,minor=1337):return {"targets":[1],"ops":[{"op":"add_cash","uah":minor/100}],"note":"Synthetic 241"}
def sql_probe(Desktop,exe,root,seed,tmp,baseline):
    app=Desktop(exe,tmp/"profile",root)
    with app:
        orig=app.create(seed);a=app.copy(orig);b=app.copy(orig)
        src_before=app.journal(orig);b_before=app.journal(b);app.open(a);start=app.cash()
        w,ta=call(app,"/api/world")
        if baseline:
            assert not ta and not w.get("god_context")
            call(app,"/api/god",money(app));call(app,"/api/god",money(app))
            assert app.cash()-start==2674 and len(sql(app,a)[0])==2
            assert app.journal(orig)==src_before and app.journal(b)==b_before
            return {"baseline_bare_two_deliveries_minor":2674,"baseline_events":2,"original_unchanged":True}
        assert ta and w["world_id"]==a
        env={"command":money(app),"confirmation":dict(w["god_context"],id="1"*32)}
        first,_=call(app,"/api/god",env,ta)
        again,_=call(app,"/api/god",env,ta)
        assert first["seq"]==again["seq"] and again["replayed"] and not first["replayed"]
        call(app,"/api/god",dict(env,command=money(app,999)),ta,409)
        assert app.cash()-start==1337 and sql(app,a)==([first["seq"]],1)
        app.open(b);call(app,"/api/god",env,ta,412);assert app.journal(b)==b_before
        app.open(a);call(app,"/api/resident/1",view=ta,expected=412)
    with app:
        app.open(a);w,t=call(app,"/api/world"); assert t and t!=ta
        r,_=call(app,"/api/god",env,t);assert r["replayed"] and r["seq"]==first["seq"]
        stale={"command":env["command"],"confirmation":dict(env["confirmation"],id="2"*32)}
        err,seen=call(app,"/api/god",stale,t,412);assert err["code"]=="stale_god_confirmation" and seen==t
        nxt={"command":env["command"],"confirmation":dict(w["god_context"],id="3"*32)}
        second,_=call(app,"/api/god",nxt,t)
        assert not second["replayed"] and app.cash()-start==2674 and sql(app,a)==([first["seq"],second["seq"]],2)
        assert app.journal(orig)==src_before and app.journal(b)==b_before
    return {"first_and_replay_same_seq":True,"delta_same_key_minor":1337,"delta_two_keys_minor":2674,
            "restart_replay":True,"conflicting_parameters":409,"stale_same_world":412,"stale_foreign":412,
            "sqlite_receipts":2,"sqlite_god_rows":2,"copy_b_and_original_unchanged":True}
def ui_probe(Desktop,exe,root,seed,tmp,baseline,shots):
    with Desktop(exe,tmp/"ui-profile",root) as app,sync_playwright() as pw:
        wid=app.create(seed+31);w=app.snap()
        p1,p2=w["residents"][:2]
        b=pw.chromium.launch(executable_path=os.environ.get("CHROMIUM","/usr/bin/chromium"),args=["--no-sandbox","--disable-dev-shm-usage"])
        page=b.new_page(viewport={"width":1160,"height":850});page.set_default_timeout(12000)
        held=[];posts=[];errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        def route(r):
            if not r.request.url.startswith(app.url+"/"):return r.abort()
            if r.request.url.endswith("/api/resident/1"):held.append(r);return
            if r.request.url.endswith("/api/god") and r.request.method=="POST":posts.append(r.request.post_data_json)
            r.continue_()
        page.route("**/*",route);page.goto(app.url,wait_until="domcontentloaded")
        page.wait_for_function("window.__aiw?.R.world.value?.residents?.length>1")
        page.evaluate("async()=>{const {openGod}=await import('/app/ui/god.js');await openGod({id:1})}")
        age=page.locator('[data-f=age]');name=page.locator('[data-f=rename]')
        if baseline:
            assert name.input_value()=="" and age.input_value()=="30" and p1["name"]
            out={"baseline_delayed_dossier_age":30,"baseline_delayed_dossier_name_blank":True}
        else:
            assert name.input_value()==p1["name"] and int(age.input_value())==p1["age"]
            assert page.locator('[data-f=city]').input_value()==p1["city"]
            assert int(page.locator('[data-f=followers]').input_value())==p1["followers"]
            assert float(page.locator('[data-f=wage]').input_value())==p1["wage_uah"]
            assert page.locator('[data-f=home]').input_value()==str(p1["owns_home"]).lower()
            page.locator('[name=gm][value=sel]').check()
            page.locator('[data-sel="1"]').uncheck();page.locator('[data-sel="2"]').check()
            assert name.input_value()==p2["name"] and int(age.input_value())==p2["age"]
            assert page.locator('.gw-current').get_attribute('data-resident')=='2'
            if shots:
                page.locator('.gw-tile[data-key=misc]').click();page.screenshot(path=str(shots))
            page.get_by_role("button",name="Отмена",exact=True).click()
            page.keyboard.press("Alt+g");page.locator('[data-sel="1"]').check()
            page.locator('.gw-tile[data-key=money]').click();field=page.locator('[data-f=uah]')
            field.fill('1.234');expect(page.locator('#gd-go')).to_be_disabled()
            field.fill('13.37');start=app.cash();page.locator('#gd-go').click()
            page.locator('[data-confirm=yes]').click();expect(page.locator('.gw-back')).to_have_count(0)
            assert len(posts)==1 and posts[0]["command"]["targets"]==[1] and app.cash()-start==1337 and sql(app,wid)[1]==1
            assert not held and not errors,(len(held),errors)
            out={"first_and_changed_character_from_snapshot":True,"separate_dossier_requests":len(held),
                 "fractional_kopeck_rejected":True,"browser_confirmed_minor":1337,"page_errors":errors}
        if not baseline:
            # A fresh tab with initial state deliberately delayed. Do not inject
            # state into the app: both snapshot transports are paused at delivery.
            cold=b.new_context();cold.route_web_socket("**/*",lambda ws:None)
            fresh=cold.new_page();waiting=[];cold_posts=[]
            def pause(r):
                if not r.request.url.startswith(app.url+"/"):return r.abort()
                if r.request.url.split("?")[0].endswith("/api/world"):waiting.append(r);return
                if r.request.url.endswith("/api/god") and r.request.method=="POST":cold_posts.append(1)
                r.continue_()
            fresh.route("**/*",pause);fresh.goto(app.url,wait_until="domcontentloaded")
            was=fresh.evaluate("""async()=>{const {R}=await import('/app/core/store.js');
              const {openGod}=await import('/app/ui/god.js');const missing=!R.world.value;
              await openGod({id:1});return [missing,!!document.querySelector('.gw-back')]}""")
            assert was==[True,False] and not cold_posts,(was,cold_posts)
            for r in waiting:r.continue_()
            cold.close();out["empty_world_opened_form"]=False;out["empty_world_posts"]=len(cold_posts)
        for r in held:r.abort()
        b.close();return out
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--bin",type=Path,required=True);p.add_argument("--root",type=Path,required=True)
    p.add_argument("--seed",type=int,default=241031);p.add_argument("--baseline",action="store_true");p.add_argument("--shot",type=Path)
    a=p.parse_args()
    with tempfile.TemporaryDirectory() as t:
        t=Path(t);D=module(t);exe=a.bin.resolve();root=a.root.resolve()
        print(json.dumps({"seed":a.seed,"binary_sha256":hashlib.sha256(exe.read_bytes()).hexdigest(),
          **sql_probe(D,exe,root,a.seed,t,a.baseline),**ui_probe(D,exe,root,a.seed,t,a.baseline,a.shot)},sort_keys=True),flush=True)
