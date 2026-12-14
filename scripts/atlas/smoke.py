import os
import shutil
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch(
        executable_path=os.getenv("CHROMIUM", None),
        args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
    )
    page = b.new_page(viewport={"width": 1120, "height": 710}, reduced_motion="reduce")
    page.set_default_timeout(180000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)[:300]))
    page.on(
        "console", lambda m: errors.append(m.text[:300]) if m.type == "error" else None
    )

    def check(f, name, wide):
        f.wait_for_function(
            "city=>window.__aiw?.ready && window.__aiw.city===city", arg=name
        )
        st = f.evaluate("window.__aiw")
        print(name, st["season"], st["time"], st["weather"], st["draws"], flush=True)
        assert (
            st["overview"] == wide
            and not st["errors"]
            and st["loaded"] == st["expected"]
        )
        return st

    base = os.getenv("AIWORLD_URL", "http://127.0.0.1:8787")
    if len(sys.argv) == 1:
        page.goto(base + "/#/world")
        for city, wide in [("kyiv", False), ("newyork", True), ("prague", False)]:
            page.locator('#wd-cities [data-id="' + city + '"]').click()
            frame = page.locator("#wd-frame").element_handle().content_frame()
            frame.wait_for_url(
                "**/kyiv.html" + ("" if city == "kyiv" else "?city=" + city)
            )
            initial = check(frame, city, wide)
            assert (
                frame.locator("#cityName").inner_text()
                == page.locator("#wd-cities .on").inner_text()
            )
            assert frame.locator("#season").input_value() == "calendar"
            if city == "newyork":
                assert initial["live"]["cars"] > 0
                frame.eval_on_selector("#train", "b=>b.click()")
                assert check(frame, city, True)["live"]["trains"] == 1
                frame.eval_on_selector("#traffic", "b=>b.click()")
                frame.wait_for_function(
                    "window.__aiw.live?.reused && window.__aiw.live.phase>0"
                )
                frame.eval_on_selector("#traffic", "b=>b.click()")
                frame.wait_for_function("!window.__aiw.live.reused")
                paused = frame.evaluate("window.__aiw.live.phase")
                frame.eval_on_selector("#channel", "b=>b.click()")
                assert check(frame, city, True)["live"]["phase"] == paused
                frame.eval_on_selector("#traffic", "b=>b.click()")
                frame.wait_for_function(
                    "p=>window.__aiw.live?.reused && window.__aiw.live.phase>p",
                    arg=paused,
                )
                frame.eval_on_selector("#traffic", "b=>b.click()")
                frame.wait_for_function("!window.__aiw.live.reused")
                frame.eval_on_selector("[data-mode=rain]", "b=>b.click()")
                assert check(frame, city, True)["weather"] == "rain"
                frame.eval_on_selector(
                    "#hour", "s=>{s.value=23;s.dispatchEvent(new Event('change'))}"
                )
                check(frame, city, True)
                frame.eval_on_selector("#avenue", "b=>b.click()")
                assert check(frame, city, False)["live"] is None
                frame.fill("#search", "Broadway")
                frame.wait_for_selector("#results button")
                print(frame.locator("#results button").first.inner_text(), flush=True)
            if city == "prague":
                assert frame.locator("#districts button").count() > 100
    else:
        # Stream the large HTML instead of copying it over the DevTools protocol.
        file = Path(sys.argv[1])

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path != "/city.html":
                    return self.send_error(404)
                self.send_response(200)
                self.send_header("Content-Type", "text/html;charset=utf-8")
                self.send_header("Content-Length", str(file.stat().st_size))
                self.end_headers()
                with file.open("rb") as input_file:
                    shutil.copyfileobj(input_file, self.wfile)

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            url = f"http://127.0.0.1:{server.server_port}/city.html"
            page.route(
                "**/*", lambda r: r.continue_() if r.request.url == url else r.abort()
            )
            page.on("requestfailed", lambda r: errors.append(r.url))
            page.goto(url)
            if page.locator("body").get_attribute("data-start") == "quarter":
                name = page.evaluate("window.atlasCity")
                assert name in {
                    "berlin",
                    "istanbul",
                    "london",
                    "lviv",
                    "prague",
                    "tbilisi",
                }
                if len(sys.argv) > 2:
                    assert name == sys.argv[2]
                for pose in ["quarter", "lane", "terrace"]:
                    if pose != "quarter":
                        page.eval_on_selector("#" + pose, "b=>b.click()")
                    street = check(page, name, False)["street"]
                    assert street["shops"] > 0, pose
                    if name == "istanbul" and pose != "lane":
                        assert street["trams"] == 1 and street["walkers"] > 0
                    if name == "london" and pose == "quarter":
                        assert street["buses"] > 0
            else:
                street_start = (
                    page.locator("body").get_attribute("data-start") == "marks"
                )
                check(page, "newyork", not street_start)
                assert page.locator("#cityName").inner_text() == "Нью-Йорк"
                page.eval_on_selector("#bronx", "b=>b.click()")
                first = check(page, "newyork", True)
                assert (
                    first["district"]["homes"] > 1000 and first["district"]["cars"] > 0
                )
                page.evaluate(
                    "()=>{document.querySelector('#central').click();document.querySelector('#astoria').click()}"
                )
                last = check(page, "newyork", True)
                assert last["x"] > 4600 and last["district"]["trees"] > 500
                assert 0 < last["district"]["trimCount"] <= 12500
                assert 0 < last["district"]["serviceCount"] <= 950
                page.eval_on_selector("#washington", "b=>b.click()")
                arch = check(page, "newyork", True)
                assert arch["r"] < 400 and arch["district"]["serviceCount"] > 0
                page.eval_on_selector("#marks", "b=>b.click()")
                street = check(page, "newyork", False)["street"]
                for key in [
                    "shops",
                    "stairs",
                    "signals",
                    "cars",
                    "taxis",
                    "rooftops",
                    "balconies",
                ]:
                    assert street[key] > 0, key
                page.eval_on_selector("#landmark", "b=>b.click()")
                assert check(page, "newyork", False)["district"] is None
            server.shutdown()
    assert not errors, errors
    b.close()
