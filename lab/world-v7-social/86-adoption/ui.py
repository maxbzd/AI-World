"""Browser checks for the standalone product store. Inputs are snapshots, never saves."""
import argparse
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

p = argparse.ArgumentParser()
p.add_argument("page", type=Path)
p.add_argument("out", type=Path)
p.add_argument("--control81", type=Path)
args = p.parse_args()
args.out.mkdir(parents=True, exist_ok=True)
page = args.page.resolve()
html = page.read_text()
cards = json.loads(re.search('<script id="data" type="application/json">(.+?)</script>', html).group(1))
assert {c["service_key"] for c in cards if c["owner_kind"]=="system"}=={"x","threads","instagram","tiktok","youtube","telegram","discord"}
assert sum(c["service_key"]=="youtube" for c in cards)==1
if args.control81:
    ctr = json.loads(args.control81.read_text())
    assert (ctr["audience"]["links"], ctr["audience"]["unique_known"]) == (7, 5)
    assert ctr["fixture_83_89"]["likes_after_unlike"] == 0
    assert ctr["fixture_83_89"]["share"]["received_text"] is None
    assert ctr["after_revocation"]["link"] is None and ctr["reopened_revision"] == 32
    assert ctr["locked"]["posts"] == []
    for c in cards:
        if c["owner_kind"]=="system":
            original = next(o for o in ctr["apps"] if o["app_id"] == c["app_id"])
            assert all(original[k]==c[k] for k in ["service_key","name","capabilities","owner_kind","owner_id"])
            assert not c["registered"] and not c["installed"]
    assert "Код мастерской" not in html
    print("81 control: 7/5, revoked, 7 services, no synthetic installation")

def shot(pg, name):
    path = args.out/(name+".jpg")
    pg.screenshot(path=path,quality=88,animations="disabled")
    print(name,hashlib.sha256(path.read_bytes()).hexdigest())

errors, network = [], []
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"),headless=True)
    print("Chromium", browser.version)
    for width in (1440, 768, 390, 320):
        pg = browser.new_page(viewport={"width":width,"height":960 if width>=768 else 844},
                              locale="ru-RU", reduced_motion="reduce",offline=True)
        pg.on("pageerror",lambda x:errors.append(str(x)))
        pg.on("request",lambda x:network.append(x.url) if not x.url.startswith("file:") else None)
        pg.set_default_timeout(3000)
        pg.goto(page.as_uri())
        assert not errors,errors
        assert pg.locator(".item").count()==len(cards)
        payload = pg.locator("#data").text_content()
        search = pg.locator("#search")
        for term, result in [("X (Twitter)","1"),("twitter","1"),("SHORTS","5"),("Discord","7"),("Threads","2")]:
            search.fill(term)
            assert pg.locator(".item").count()==1
            assert pg.locator(".item").get_attribute("data-app")==result
        search.fill("нет такого приложения")
        assert pg.locator(".empty").is_visible()
        search.fill("")
        pg.get_by_role("button",name="В Киеве").click()
        assert pg.locator(".item").count()==sum(c["city"]=="kyiv" for c in cards)
        pg.get_by_role("button",name="Закрытые").click()
        assert pg.locator(".item").count()==sum(c["status"]=="closed" for c in cards)
        pg.get_by_role("button",name="Все",exact=True).click()
        assert pg.evaluate("document.body.scrollWidth<=innerWidth")
        if width==390:shot(pg,"store-390")
        target=pg.locator('[data-app="1000001"]')
        target.focus()
        pg.keyboard.press("Enter")
        assert pg.locator("#detail h2").inner_text()=="Конверт"
        assert "undefined" not in pg.locator("#detail").inner_text()
        current = next(c for c in cards if c["app_id"]==1000001)
        assert [int(n) for n in pg.locator(".stats strong").all_inner_texts()] == [current[k] for k in ("active_7d","active_30d","churn_30d","installed","registered","removed_30d")]
        assert pg.locator(".history").count()==len(current["releases"])
        assert pg.evaluate("document.body.scrollWidth<=innerWidth")
        if width==1440:shot(pg,"store-1440")
        if width==390:shot(pg,"details-390")
        pg.locator("summary").click()
        pg.locator("#amount").fill("1400,00")
        assert "150,00" in pg.locator("output").inner_text()
        pg.locator("#amount").fill("-1")
        assert "Введите" in pg.locator("output").inner_text()
        pg.locator("#amount").fill("1400,00")
        if width==1440:
            pg.locator("output").scroll_into_view_if_needed()
            shot(pg,"plan-1440")
        assert pg.locator("#data").text_content()==payload
        if width<=770:
            pg.keyboard.press("Escape")
            assert target.evaluate("e=>document.activeElement===e")
        if any(c["status"]=="closed" for c in cards):
            pg.get_by_role("button",name="Закрытые").click()
            pg.locator(".item").first.click()
            assert pg.locator("#detail summary").count()==0
        print(width,"px OK")
        pg.close()

    # Tamper only with a separate presentation fixture, not the actual frames above.
    with tempfile.TemporaryDirectory() as tmp:
        attack = Path(tmp)/"adversarial.html"
        hostile = "А"*300+"<img id=x onerror=alert(1)>"
        attack.write_text(html.replace("Конверт",hostile.replace("<",r"\u003c")))
        pg = browser.new_page(viewport={"width":320,"height":800},offline=True)
        pg.goto(attack.as_uri())
        pg.locator('[data-app="1000001"]').click()
        assert pg.locator("#x").count()==0
        assert pg.locator("#detail h2").inner_text()==hostile
        assert pg.evaluate("document.body.scrollWidth<=innerWidth")
        pg.close()
    browser.close()
assert not network and not errors,(network,errors)
print("No network, no exceptions, read-only projection, hostile label rendered as text.")
