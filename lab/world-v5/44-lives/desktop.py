"""Desktop acceptance: isolated data, MockMind, real Chromium. No input save, no API provider."""
import copy
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from playwright.sync_api import sync_playwright


def probe(exe, user, demo_exe=None):
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        port = reserved.getsockname()[1]
    base = f"http://127.0.0.1:{port}"

    def call(path, body=None, reject=False):
        request = Request(base + path, data=None if body is None else json.dumps(body).encode(),
                          headers={"X-AIWorld": "1", "Content-Type":"application/json"})
        try:
            with urlopen(request, timeout=90) as r:
                assert not reject, path
                return json.load(r)
        except HTTPError as e:
            if reject and e.code in (400,409):
                return None
            raise AssertionError((path,e.code,e.read().decode())) from e

    Path(user,"settings.json").write_text(json.dumps(dict(check_updates=False, mode="mock")))
    root = Path(__file__).resolve().parents[3]
    app = subprocess.Popen([exe, "--data", user, "--no-browser", "--port", str(port)],
                           env=dict(os.environ, AIWORLD_HOME=str(root), AIWORLD_NO_BROWSER="1"))
    try:
        for _ in range(200):
            try:
                if call("/app/api/ping")["pid"] == app.pid:
                    break
            except OSError:
                time.sleep(.1)
        else:
            raise AssertionError("desktop did not start")
        call("/app/api/worlds",dict(name="Quick44",seed=44001,residents=120,studio=False))
        residents=call("/api/world")["residents"]
        assert any(p.get("occupation") for p in residents)
        assert len({p["city"] for p in residents}) >= 6
        print("Quick: multi-city, 120 residents,",sum(bool(p.get("occupation")) for p in residents),"specialties")
        call("/app/api/world/close",{})
        wid=call("/app/api/worlds",dict(name="Cast44",seed=44002,residents=18,studio=True))["id"]
        route=f"/app/api/studio/{wid}/"
        draft=call(route+"prepare",{"offline":True})
        assert len(draft["people"])==18
        for p in draft["people"]:
            assert p["portrait"]["biography"]
        first=draft["people"][0]
        first.update(age=33,profession="Архивист туманных прогнозов",
                     occupation=dict(field="evidence",schedule="part_time"),wage=7800,cash=50000)
        first["portrait"]["daily_life"]["hobbies"]=["личный канал о городе"]
        payload=dict(people=draft["people"],revision=draft["revision"],photos={})
        invalid=copy.deepcopy(payload)
        invalid["people"][0]["occupation"]["schedule"]="freelance"
        call(route+"start",invalid,reject=True)
        call(route+"start",dict(payload,revision="old"),reject=True)
        call(route+"start",payload)
        api="/api/resident/1"
        def verify():
            d=call(api)
            assert d["work"]["profession"]==first["profession"]
            assert d["work"]["occupation"]==first["occupation"]
            assert d["work"]["duties"]["field"]=="evidence"
            assert d["work"]["duties"]["channel_hobby"]
            assert d["work"]["wage_uah"]==7800
        verify()
        draft=call(route+"prepare",{"offline":True,"admit":True})
        opts=dict(id=19,admit=True,random=44005,revision=draft["revision"])
        candidate=call(route+"create-character",opts)["person"]
        assert candidate==call(route+"create-character",opts)["person"]
        assert candidate["id"]==19 and candidate["portrait"]["biography"]
        call(route+"start",dict(people=[candidate],revision=draft["revision"],photos={},admit=True))
        call("/app/api/world/close",{})
        call(f"/app/api/worlds/{wid}/open",{})
        verify()
        assert call("/api/resident/19")["name"]==candidate["name"]
        print("Offline bulk cast, stale/invalid rejected; custom job, hobby, deterministic admission and reopen: OK")
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv("CHROMIUM","/usr/bin/chromium"),args=["--disable-dev-shm-usage"])
            errors=[]
            for width in (390,1366):
                page=browser.new_page(viewport={"width":width,"height":900})
                page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(base+"/#/resident/1")
                page.locator('.dr-tabs [data-tab="money"]').click(timeout=25000)
                panel=page.locator(".dr-content")
                panel.get_by_text("Личный канал о городе",exact=True).wait_for(timeout=10000)
                text=panel.inner_text()
                for expected in ["Проверка фактов","Архивист туманных прогнозов","Внешний работодатель"]:
                    assert expected in text, expected
                overflow=panel.locator(".kv").evaluate_all(
                    """rows=>rows.filter(r=>r.querySelector("span")?.textContent==="Источник" ||
                    r.querySelector("span")?.textContent==="Сфера").map(r=>r.scrollWidth-r.clientWidth)""")
                assert overflow and max(overflow)<=2, (width,overflow)
                assert not errors, errors
                print(f"Chromium {width}: work projection, no clipped source/skill line or JS errors")
                page.close()
            browser.close()
        if demo_exe:
            # A new profile entry, just like the standalone demo ZIP. Never rename
            # a live database: SQLite may still own its WAL right after a close.
            call("/app/api/world/close",{})
            worlds=Path(user,"worlds").resolve()
            assert worlds.parent == Path(user).resolve()
            demo="w44demo"
            folder=worlds/demo
            folder.mkdir()
            original=folder/"world.db"
            subprocess.run([demo_exe,"--demo",original], check=True)
            before=original.read_bytes()
            assert subprocess.run([demo_exe,"--demo",original], capture_output=True).returncode!=0
            assert original.read_bytes()==before
            meta=dict(id=demo,name="Разные жизни · 18 историй",created=int(time.time()),
                      seed=44001,residents=18,version="0.3.2 / PR 40")
            (folder/"meta.json").write_text(json.dumps(meta,ensure_ascii=False), encoding="utf-8")
            assert any(w["id"]==demo and w["residents"]==18
                       for w in call("/app/api/worlds")["worlds"])
            call(f"/app/api/worlds/{demo}/open",{})
            roster=call("/api/world")["residents"]
            assert len(roster)==18
            assert call("/api/resident/13")["work"]["duties"]["channel_hobby"]
            assert call("/api/resident/17")["work"]["duties"]["motive"] != call("/api/resident/18")["work"]["duties"]["motive"]
            call("/api/run",dict(days=30))
            before=call("/api/world")
            call("/app/api/world/close",{})
            call(f"/app/api/worlds/{demo}/open",{})
            after=call("/api/world")
            assert after["date"]==before["date"] and after["residents"]==before["residents"]
            print("Demo: 18 residents, cashier's channel, distinct factory motives; 30 days and reopen OK")

    finally:
        app.terminate()
        app.wait(timeout=15)


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="aiworld-duties-") as user:
        probe(sys.argv[1],user,sys.argv[2] if len(sys.argv)>2 else None)
