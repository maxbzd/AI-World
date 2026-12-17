"""Runs only synthetic scenarios on loopback, never starts a world."""
import argparse
from contextlib import contextmanager
import json, os, secrets, socket, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, Request
from urllib.error import HTTPError
from serve import FIXTURE

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
NET=build_opener(ProxyHandler({}))
def api(url,body=None):
    req=Request(url,data=None if body is None else json.dumps(body).encode(),headers={"Content-Type":"application/json"})
    with NET.open(req,timeout=12) as r:return json.load(r)

def local_env():
    # Child processes need no inherited account credentials or provider keys.
    names=('PATH','SystemRoot','WINDIR','HOME','LANG','TEMP','TMP','LD_LIBRARY_PATH')
    return {**{k:os.environ[k] for k in names if k in os.environ},"NO_PROXY":"*","no_proxy":"*",
            "AIWORLD_HOME":str(ROOT),"PYTHONDONTWRITEBYTECODE":"1"}

@contextmanager
def server(tmp,fault=None):
    token=secrets.token_hex(24)
    cmd=[sys.executable,str(HERE/"serve.py"),"--ledger",str(tmp/"ledger.sqlite"),"--port","0"]
    if fault:cmd+=["--simulate",fault]
    proc=subprocess.Popen(cmd,env={**local_env(),"MIND205_TOKEN":token},stdout=subprocess.PIPE,text=True)
    try:
        row=json.loads(proc.stdout.readline())
        yield f"http://127.0.0.1:{row['port']}/v1",token,proc
    finally:
        proc.terminate();proc.wait(timeout=10)

def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0));return sock.getsockname()[1]

def cli_test(binary):
    outputs={}
    for fault in [None,"429","cold","partial","timeout"]:
        with tempfile.TemporaryDirectory() as d:
            tmp=Path(d)
            with server(tmp,fault) as (url,token,proc):
                config=tmp/"providers.toml"
                config.write_text(f'[[mind]]\nname="lab205"\nbase_url="{url}"\nmodel="mind205-mock"\napi_key_env="MIND205_TOKEN"\nrpm=600\nrpd=1\nmax_tokens=256\nmax_attempts=1\ntimeout_secs=1\n')
                env={**local_env(),"MIND205_TOKEN":token}
                def run(args):
                    p=subprocess.run([str(binary)]+args+["--providers",str(config)],cwd=ROOT,env=env,
                               capture_output=True,encoding="utf8",timeout=18,check=True)
                    assert token not in p.stdout+p.stderr
                    return p.stdout
                if not fault:
                    try:api(url+"/models")
                    except HTTPError as e:assert e.code==401
                    else:raise AssertionError("no auth required")
                    assert "mind205-mock" in run(["models","--provider","lab205"])
                args=["probe","--mind","lab205","--repeat","1"]
                out=run(args)
                if fault:assert "ОШИБКА" in out and FIXTURE["thought"] not in out,(fault,out)
                else:
                    assert FIXTURE["thought"] in out and "ОШИБКА" not in out,out
                    assert "ОШИБКА" in run(args),"duplicate accepted"
                with sqlite3.connect(tmp/"ledger.sqlite") as db:n=db.execute("SELECT sum(n) FROM spend").fetchone()[0]
                assert n==1
                outputs[fault or "success"]={"accepted_attempts":n,"parsed":not fault, "wire": json.loads(proc.stdout.readline())}
    return outputs

def desktop(binary,chromium):
    from playwright.sync_api import sync_playwright
    with tempfile.TemporaryDirectory() as d:
        tmp=Path(d)
        with server(tmp) as (url,token,proc):
            env=local_env(); ap=port()
            app=subprocess.Popen([str(binary),"--port",str(ap),"--data",str(tmp/"game"),"--no-browser","--session-settings"],
                                 env=env,cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            base=f"http://127.0.0.1:{ap}"
            try:
                for i in range(100):
                    try:
                        if api(base+"/app/api/ping")["pid"]==app.pid:break
                    except OSError:pass
                    time.sleep(.1)
                else:raise RuntimeError("Desktop not ready")
                assert api(base+"/app/api/state")["session_settings"]
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(executable_path=chromium,headless=True,args=["--disable-background-networking"])
                    page=browser.new_page(service_workers="block")
                    page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base+"/") else r.abort())
                    page.goto(base+"/menu/")
                    page.locator('[data-go=settings]:visible').first.click()
                    page.locator('#section-2').click()
                    for id_,v in [('c-name','lab205'),('c-url',url),('c-model','mind205-mock'),('c-key',token)]:
                        page.locator('#'+id_).fill(v)
                    page.locator('#c-add').click();page.locator('#sv').click();page.locator('#section-1').click()
                    svc=page.locator('[data-env="CUSTOM_LAB205_API_KEY"]')
                    svc.locator('.svc-h').click()
                    with page.expect_response(lambda r:r.url==base+"/app/api/settings/test") as pending:
                        svc.locator('[data-a=test]').first.click()
                    checked=pending.value.json()
                    assert checked['ok'] and checked['thought']==FIXTURE['thought'] and checked['intents']==FIXTURE['intents'],checked
                    page.locator('#section-0').click();page.locator('[data-mode=mock]').click()
                    page.locator('#sv').click()
                    for _ in range(40):
                        if api(base+"/app/api/settings")["mode"]=="mock":break
                        time.sleep(.1)
                    else:raise AssertionError("not back on local rules")
                    browser.close()
                assert not (tmp/"game/settings.json").exists()
                worlds=api(base+"/app/api/worlds")
                assert worlds==[] or worlds.get("worlds")==[],worlds
                wire=json.loads(proc.stdout.readline());assert wire=={"model":"mind205-mock","roles":["system","user"],"temperature":0.8,"max_tokens":3000,"json_mode":True},wire
                return {"wire":wire,"returned_to_rules":True,"session_settings":True,"worlds":0,"thought_matches":True,"intents_match":True,"settings_file":False}
            finally:app.terminate();app.wait(timeout=10)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--cli",type=Path);p.add_argument("--desktop",type=Path)
    p.add_argument("--chromium",default="/usr/bin/chromium")
    a=p.parse_args();data={}
    if a.cli:data["cli"]=cli_test(a.cli.resolve())
    if a.desktop:data["desktop"]=desktop(a.desktop.resolve(),a.chromium)
    assert data,"pass --cli and/or --desktop"
    print(json.dumps(data,indent=2))
