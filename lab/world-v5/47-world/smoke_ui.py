"""Optional real-browser check. Install Playwright and Chromium separately."""
import os
from pathlib import Path
import tempfile
import threading

from playwright.sync_api import sync_playwright, expect

from experiment import archived, build, load_run
from run import Lab, listen


def smoke(url, home, evidence):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None,
                                             args=["--disable-gpu"])
        page = browser.new_page(viewport={"width": 1366, "height": 900}, locale="ru-RU")
        failures = []
        page.set_default_timeout(60000)
        expect.set_options(timeout=30000)
        page.on("pageerror", lambda exc: failures.append(str(exc)))
        page.on("response", lambda r: failures.append(str(r.status)+" "+r.url.split("/")[-1])
                if r.status >= 400 else None)
        page.goto(url,wait_until='domcontentloaded')
        print('Ready: navigation and form',flush=True)
        query = page.locator
        expect(query(".rule")).to_have_count(3)
        page.click("#projection summary")
        expect(query("#effect")).to_contain_text("аренда +60% · энергия -7 · маршрут +120%")
        page.fill("#day","3")
        expect(query("#effect")).to_contain_text("энергия 0")
        page.fill("#day","31")
        expect(query("#effect")).to_contain_text("аренда 0% · энергия 0 · маршрут 0%")
        page.fill("#day","2")
        page.select_option("#from","lviv")
        expect(query("#effect")).to_contain_text("аренда 0% · энергия 0 · маршрут +120%")
        page.click("#projection summary")
        page.click("#god")
        expect(query("#entrance")).to_be_hidden()
        page.click("#god")
        page.click("#city")
        expect(query(".rule summary").last).to_have_text("Киев")
        page.click("#world")
        expect(query(".rule summary").last).to_have_text("Весь мир")
        page.click("#spring")
        expect(query("#preview")).to_contain_text("-40")
        page.click("#clear")
        expect(query(".rule")).to_have_count(0)
        for _ in range(6):
            page.click("#add")
        expect(query("#add")).to_be_disabled()
        query(".remove").last.click()
        expect(query("#add")).to_be_enabled()
        query(".rule summary").first.click()
        query('.cities input[value="kyiv"]').first.check()
        query('.cities input[value="lviv"]').first.check()
        expect(query("#preview")).to_contain_text("Киев, Львов")
        query(".amount").first.fill("0")
        assert not query("form").evaluate("x=>x.checkValidity()")
        page.click("#storm")
        page.fill("#size", "121")
        assert not query("form").evaluate("x=>x.checkValidity()")
        page.fill("#size", "120")
        page.click("#go")
        expect(query("#cancel")).to_be_visible()
        page.click("#cancel")
        expect(query("#notice")).to_contain_text("Отменено", timeout=15000)
        assert not archived(home)
        page.fill("#size", "24")
        page.click("#go")
        expect(query("#results")).to_be_visible(timeout=240000)
        print('Ready: comparison',flush=True)
        expect(query("#caption")).to_contain_text("А/А совпало")
        expect(query("#stories button")).to_have_count(3)
        expect(query("#stories")).to_contain_text("№1217")
        expect(query("#stories")).to_contain_text("кредит")
        expect(query("#gap")).to_contain_text("Б − А: +3")
        page.select_option("#measure","uses")
        expect(query("#gap")).to_contain_text("Б − А: +9")
        page.click("#clear")
        page.fill("#size","20")
        page.click("#results details:first-of-type summary")
        page.click("#reuse")
        expect(query("#size")).to_have_value("24")
        expect(query(".rule")).to_have_count(3)
        page.click("#results details:first-of-type summary")
        run, = archived(home)
        before = load_run(home, run)
        assert before["config"]["residents"] == 24
        assert before["config"]["warm"] == 21
        assert before["config"]["rules"][0]["cities"] == ["kyiv"]
        for d in [1,7,30,90]:
            page.get_by_role("button", name="+"+str(d), exact=True).click()
            expect(query("#date")).to_contain_text("День "+str(d)+" · ")
        for i in range(3):
            query("#stories button").nth(i).click()
            expect(query("#events")).to_have_attribute("aria-busy", "false")
            expect(query("#events h3")).to_have_count(2)
            expect(query("#events")).to_contain_text("№")
            expect(query("#events h3").first).to_contain_text(before["seed"]["people"][str(before["stories"][i])]["name"])
        for lane in ["А","Б"]:
            page.get_by_role("button", name="Открыть "+lane, exact=True).click()
            expect(query("#events h3")).to_have_count(1)
            expect(query("#events h3")).to_contain_text(lane+" · ")
        page.get_by_role("button", name="Сравнить", exact=True).click()
        # A slow machine can finish the first interval before Playwright polls.
        # Observe the actual UI transitions instead of requiring an instant read.
        page.evaluate("""() => {
          const title = document.querySelector('#date');
          window.cuts = [];
          new MutationObserver(()=>{title.dataset.seen=window.cuts.push(title.textContent.split(' ')[1]);})
            .observe(title,{childList:true});
        }""")
        page.select_option("#speed", "4")
        page.click("#play")
        expect(query("#date")).to_have_attribute("data-seen", "4", timeout=30000)
        assert page.evaluate("window.cuts.slice(0,4)") == ["1","7","30","90"]
        expect(query("#date")).to_contain_text("День 90 ·")
        assert load_run(home,run) == before
        print('Ready: speed and records',flush=True)
        page.reload(wait_until='domcontentloaded')
        print('Ready: restored page',flush=True)
        page.click("#open")
        expect(query("#events h3")).to_have_count(2)
        for width in [1920,1366,841,390,320]:
            page.set_viewport_size({"width": width,"height": 940})
            page.evaluate("window.scrollTo(0,0)")
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
            if evidence and width in [1366,390]:
                page.screenshot(path=str(evidence / f"screen{width}.png"))
        if evidence:
            page.set_viewport_size({"width":1366,"height":940})
            page.evaluate("document.querySelector('#stories').scrollIntoView({block:'center'});window.scrollBy(0,-90)")
            page.screenshot(path=str(evidence/"stories.jpg"),quality=84)
        assert not failures, failures
        print(f"Chromium {browser.version}: full pair, A/B, all checkpoints, three stories, "
              "speed, reload, cancel, limits and five viewport widths passed")
        browser.close()


if __name__ == "__main__":
    shots = os.environ.get("SHOTS")
    with tempfile.TemporaryDirectory() as d:
        lab = Lab(build(), Path(d))
        server, url = listen(lab)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            smoke(url, lab.root, Path(shots) if shots else None)
        finally:
            lab.cancel.set()
            server.shutdown()
            server.server_close()
            thread.join()
