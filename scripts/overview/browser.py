"""Browser checks for #21. All saves are generated in a new temporary directory."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
BIN = Path(os.getenv("AIWORLD_TEST_BIN", ROOT / "target/release")).resolve()
ENV = dict(os.environ, AIWORLD_MIND="mock")
ENV.pop("AIWORLD_LLM_LOG", None)
BASE = "56a0733742d2a1481b63d71baadc3c40d54cdb50"
SIZE = {"width": 1366, "height": 768}


def make_world(db, seed, count=50):
    subprocess.run([BIN / "aiworld", "new", "--db", db, "--seed", str(seed), "--residents", str(count)],
                   env=ENV, cwd=ROOT, check=True, stdout=subprocess.DEVNULL)


@contextmanager
def server(db, executable=None):
    with subprocess.Popen([executable or BIN / "aiworld-server", "--db", db, "--port", "0"],
                          env=ENV, cwd=ROOT, stdout=subprocess.PIPE, text=True) as child:
        try:
            url = child.stdout.readline().strip().split()[-1].rstrip("/")
            assert url.startswith("http://127.0.0.1:")
            yield url
        finally:
            child.terminate()


def start(browser, original=None):
    p = browser.new_page(viewport=SIZE, reduced_motion="reduce")
    p.set_default_timeout(15000)
    errors, requests = [], []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.on("console", lambda m: errors.append(m.text) if m.type == "error" and
         not m.text.startswith("Failed to load resource") else None)
    p.on("request", lambda r: requests.append(r.url))
    p.on("response", lambda r: errors.append((r.status, r.url)) if r.status >= 400 and
         not (original and "/menu/art/" in r.url) else None)
    if original:
        p.route("**/app/pages/overview.js", lambda route: route.fulfill(
            status=200, content_type="text/javascript", body=original))
    else:
        p.route("**/app/pages/overview.js", lambda route: route.continue_())
    return p, errors, requests


def picture(p, folder, stem):
    if folder:
        folder.mkdir(parents=True, exist_ok=True)
        p.screenshot(path=folder / (stem + ".jpg"), quality=86, animations="disabled")


def open_overview(p, url, original=False):
    p.goto(url + "/#/overview")
    p.wait_for_selector("#ov-month" if original else "#ov-body[data-date] .ov-lead")
    p.wait_for_function("""() => [...document.styleSheets].some(s=>s.href?.endsWith('pages.css'))""")
    p.evaluate("() => document.fonts.ready")


def previous():
    return subprocess.check_output(["git", "show", BASE + ":viewer/app/pages/overview.js"], cwd=ROOT)


def run(p, url, months):
    response = p.request.post(url + "/api/run", data={"months": months}, timeout=180000)
    assert response.ok, response.text()


def compare(browser, url, folder):
    """Same public project in the same running save for all three paths."""
    original = previous()
    for mode in ("before", "hero", "world"):
        p, errors, _ = start(browser, original if mode == "before" else None)
        if mode == "before":
            run(p, url, 2)
        feed = p.request.get(url + "/api/news?limit=300&min=1").json()
        project = next(i for i in feed["overview"]["publications"] if i["id"] == 6)
        person = next(r for r in p.request.get(url + "/api/world").json()["residents"]
                      if r["id"] == project["owner"])
        open_overview(p, url, mode == "before")
        if mode == "hero":
            p.locator('[data-mode="hero"]').click()
        p.wait_for_timeout(900)
        picture(p, folder, mode)
        start_ms = perf_counter()
        if mode == "before":
            p.keyboard.press("Control+k")
            p.locator("#pal-q").fill(person["name"])
            p.locator(".pal-it").filter(has_text=person["name"]).first.click()
            p.locator('[data-tab="ideas"]').click()
            source = p.locator('[data-keep="idea-6"]')
            clicks = 4
            if not source.evaluate("e=>e.open"):
                source.locator("summary").first.click()
                clicks += 1
        else:
            source = p.locator('.ov-lead [data-record="p6"]')
            source.locator("summary").click()
            clicks = 1
        expect(source).to_contain_text(project["need"])
        print(mode, "actions", clicks, "ms", round((perf_counter()-start_ms)*1000), flush=True)
        if mode != "before":
            p.locator('.ov-lead > .ov-links [data-r]').first.click()
            p.wait_for_selector('.dr-tabs')
        p.keyboard.press("Escape")
        p.wait_for_selector('.drawer.open', state="hidden")
        p.locator('#page-host [data-go="planet"]').first.click()
        p.locator(f'.pl-row[data-id="{person["city"]}"]').click()
        expect(p.locator("#pl-card")).to_be_visible()
        p.go_back()
        p.wait_for_selector('#ov-month')
        if mode != 'before':
            expect(source).to_have_attribute("open", "")
            expect(p.locator(f'[data-mode="{mode}"]')).to_have_attribute("aria-pressed", "true")
        print(mode, "returned with source:", bool(p.locator('#page-host details[open]').count()), flush=True)
        assert not errors, errors
        p.close()


def measure(browser, temp, args):
    assert args.base_server and args.base_server.exists(), "supply --base-server from the reference SHA"
    original = previous()
    for size in (50, 1000):
        for i, seed in enumerate(args.seeds):
            blank = temp / f"{seed}-{size}.db"
            make_world(blank, seed, size)
            # Fresh JS context, same starting bytes, alternating run order.
            for old in ([True, False] if i % 2 == 0 else [False, True]):
                copy = temp / f"{seed}-{size}-{old}.db"
                shutil.copyfile(blank, copy)
                with server(copy, args.base_server.resolve() if old else None) as url:
                    p, errors, requests = start(browser, original if old else None)
                    p.add_init_script("""
                        requestAnimationFrame(function first() {
                          const ov = document.querySelector('#ov-body[data-date] .ov-lead');
                          const base = document.querySelector('#ov-god') &&
                            document.querySelector('.news-list') && !document.querySelector('.news-list .skel');
                          if (ov || base) {
                            requestAnimationFrame(()=>window.painted=performance.now());
                          } else requestAnimationFrame(first);
                        });
                    """)
                    open_overview(p, url, old)
                    p.wait_for_function("!!window.painted")
                    p.wait_for_timeout(1000)
                    assert not any('/api/resident/' in r for r in requests)
                    initial = [r for r in requests if '/api/' in r]
                    timing = p.evaluate("""async () => {
                      const store = await import('/app/core/store.js');
                      const R = store.R;
                      const end = Math.max(...performance.getEntriesByType("resource")
                        .filter(r=>/\\/api\\/(news|world)\\b/.test(r.name) && r.responseEnd<=painted)
                        .map(r=>r.responseEnd),0);
                      const times={first:Math.round(painted),render:Math.round(painted-end)};
                      const date=R.world.value.date;
                      window.t=times;
                      R.world.subscribe(()=> {
                        if (!times.world && R.world.value?.date!==date) times.world=performance.now();
                      });
                      R.news.subscribe(()=> {
                        if (times.news || R.news.value?.date===date) return;
                        times.news=performance.now();
                        requestAnimationFrame(()=>requestAnimationFrame(()=>{
                          times.updated=performance.now();
                        }));
                      });
                      return {...times,digest:R.world.value.digest};
                    }""")
                    before = len(requests)
                    p.locator('[data-run="day"]').click()
                    p.wait_for_function("window.t.updated && window.t.world", timeout=120000)
                    if not old:
                        p.wait_for_selector('#ov-body[data-date="2019-01-02"] .ov-lead')
                    after = p.evaluate("""async () => {
                        const {R}=await import('/app/core/store.js');
                        return {settle:Math.round(t.updated-t.world), repaint:Math.round(t.updated-t.news),
                                final:R.world.value.digest};
                    }""")
                    p.wait_for_timeout(300)
                    updates = [r for r in requests[before:] if '/api/' in r]
                    assert not errors, errors
                    print(json.dumps(dict(seed=seed, n=size, old=old, requests=before,
                                          api=len(initial), update_api=len(updates), **timing, **after)),
                          flush=True)
                    p.close()
                    if old == (i % 2 == 0):
                        first = timing, after
                    else:
                        assert timing['digest']==first[0]['digest'] and after['final']==first[1]['final']
                copy.unlink()


def layout(p):
    # Resize the CSS viewport like desktop zoom (no pinch zoom or screenshot scaling).
    for width in (390, 768, 1366, 1920):
        for zoom in (1, 1.25, 2):
            p.set_viewport_size({"width": round(width/zoom), "height": round(844/zoom)})
            result = p.evaluate("""() => {
              const root=document.querySelector('.ov');
              const bounds=root.getBoundingClientRect();
              const overflow=[...root.querySelectorAll('button,select,h2,summary,input,p')].filter(e=>{
                const b=e.getBoundingClientRect();
                return b.width>0 && (b.right>bounds.right+1 || b.left<bounds.left-1 || e.scrollWidth>e.clientWidth+2);
              });
              return {width:innerWidth,root:root.clientWidth,scroll:root.scrollWidth,
                      motion:getComputedStyle(root).animationName,
                      overflow:overflow.slice(0,6).map(e=>e.outerHTML.slice(0,95))};
            }""")
            assert not result["overflow"] and result["scroll"] <= result["root"]+1, (width, zoom, result)
            assert result["motion"] == "none", result
    p.set_viewport_size(SIZE)


def smoke(browser, url, seed, folder):
    p, errors, requests = start(browser)
    sockets = []
    def connect(ws):
        sockets.append(ws)
        ws.connect_to_server()
    p.route_web_socket("**/ws", connect)
    open_overview(p, url)
    world = p.request.get(url+"/api/world").json()
    assert world['seed'] == seed
    assert not p.evaluate("document.querySelector('.ov').scrollWidth>document.querySelector('.ov').clientWidth")
    assert p.evaluate("!document.createElement('canvas').getContext('webgl')")
    expect(p.locator(".ov-question")).to_be_visible()
    assert not any('/api/resident/' in r for r in requests)
    picture(p, folder, "first")
    print(seed, 'day one', flush=True)
    p.locator("#ov-choose").focus()
    p.keyboard.press("Enter")
    expect(p.locator("#ov-query")).to_be_focused()
    p.locator("#ov-query").fill("xxyyzzzzz")
    expect(p.locator("[data-pick]")).to_have_count(0)
    p.locator("#ov-query").fill("")
    p.locator("#ov-next").click()
    p.locator("#ov-prev").click()
    for i in range(5):
        p.locator("[data-pick]").nth(i).check()
    expect(p.locator("[data-pick]").nth(5)).to_be_disabled()
    p.locator("#ov-apply").click()
    expect(p.locator(".ov-person")).to_have_count(5)
    p.reload()
    expect(p.locator(".ov-person")).to_have_count(5)
    p.locator("#ov-choose").click()
    p.locator("#ov-reset").click()
    p.keyboard.press("Escape")
    expect(p.locator("#ov-choose")).to_be_focused()
    expect(p.locator(".ov-person")).to_have_count(5)
    p.locator("#ov-choose").click()
    p.locator("#ov-reset").click()
    p.locator("#ov-query").fill("#1")
    expect(p.locator("[data-pick]")).to_have_count(1)
    p.locator("[data-pick]").check()
    run(p, url, 2)
    p.evaluate("""async () => { window.probeStore = (await import('/app/core/store.js')).R; }""")
    p.wait_for_function("""window.probeStore.world.value.date==='2019-03-01'""")
    expect(p.locator("#ov-query")).to_have_value("#1")
    expect(p.locator("[data-pick]")).to_be_checked()
    p.locator("#ov-apply").click()
    expect(p.locator(".ov-person")).to_have_count(1)
    expect(p.locator("#ov-body")).to_have_attribute("data-date","2019-03-01")
    p.locator("#ov-choose").click()
    p.locator("#ov-reset").click()
    p.locator("#ov-apply").click()
    assert not any('/api/resident/' in r for r in requests)
    layout(p)
    print(seed, 'pins, cancellation, keyboard, 12 sizes', flush=True)
    source = p.locator('.ov-lead .ov-source').first
    expect(source).to_be_visible()
    record = source.get_attribute("data-record")
    p.locator('#ov-days').select_option("90")
    p.locator('#ov-days').select_option("30")
    expect(source).to_have_attribute('data-record', record)
    picture(p, folder, "after")
    p.set_viewport_size({"width":390,"height":844})
    picture(p, folder, "mobile")
    p.set_viewport_size(SIZE)
    link = source.locator("summary")
    link.focus()
    p.keyboard.press("Enter")
    expect(source).to_have_attribute("open","")
    picture(p, folder, "source")
    person = p.locator(".ov-lead > .ov-links [data-r]").first
    expect(person).to_be_visible()
    rid = int(person.get_attribute('data-r'))
    person.click()
    p.locator('[data-tab="ideas"]').click()
    if record.startswith('p'):
        expect(p.locator(f'[data-keep="idea-{record[1:]}"]')).to_be_visible()
    picture(p, folder, "dossier")
    p.keyboard.press("Escape")
    expect(person).to_be_focused()
    expect(source).to_have_attribute("open","")
    map_link = p.locator('.ov-after [data-go="planet"]')
    map_link.scroll_into_view_if_needed()
    top = p.locator("#view").evaluate("e=>e.scrollTop")
    map_link.click()
    city = next(r['city'] for r in world['residents'] if r['id']==rid)
    p.locator(f'.pl-row[data-id="{city}"]').click()
    expect(p.locator("#pl-card")).to_be_visible()
    p.go_back()
    expect(map_link).to_be_focused()
    expect(source).to_have_attribute("open","")
    p.wait_for_function("n => Math.abs(document.querySelector('#view').scrollTop-n)<2", arg=top)
    assert abs(p.locator("#view").evaluate("e=>e.scrollTop")-top)<2
    p.locator('[data-mode="hero"]').click()
    place = p.locator(".ov-portrait [data-place]")
    city = place.get_attribute("data-place")
    place.click()
    expect(p.locator('#pp-city')).to_have_value(city)
    p.go_back()
    expect(p.locator('.ov-portrait')).to_be_visible()
    p.locator('[data-mode="world"]').click()
    p.locator('.ov-after [data-go="news"]').click()
    firm = p.locator('.news [data-c]').first
    expect(firm).to_be_visible()
    firm.click()
    p.wait_for_selector(".drawer.open")
    p.keyboard.press('Escape')
    p.wait_for_selector(".drawer.open",state="hidden")
    p.go_back()
    expect(link).to_be_visible()
    print(seed, 'source', record, 'dossier, map, city, back, news, company', flush=True)
    link.focus()
    p.keyboard.press("Enter")
    expect(source).to_have_attribute("open","")
    y = link.bounding_box()['y']
    p.request.post(url+'/api/run',data={"days":7},timeout=90000)
    p.wait_for_function("""window.probeStore.news.value.date==='2019-03-08'""")
    expect(p.locator("#ov-update")).to_be_visible()
    expect(link).to_be_focused()
    expect(source).to_have_attribute("open","")
    assert abs(y-link.bounding_box()['y'])<2, (y,link.bounding_box()['y'])
    p.locator("#ov-update").click()
    expect(p.locator('#ov-body')).to_have_attribute('data-date','2019-03-08')
    p.locator("#ov-week").click()
    expect(p.locator('#ov-body')).to_have_attribute('data-date','2019-03-15',timeout=90000)
    sockets[-1].close()
    expect(p.locator('#ov-state')).to_have_text("Нет связи")
    expect(p.locator('#ov-week')).to_be_disabled()
    expect(p.locator('#ov-state')).to_have_text("Пауза",timeout=10000)
    p.locator("#ov-auto").click()
    expect(p.locator("#ov-auto")).to_have_text("Пауза")
    p.locator("#ov-auto").click()
    expect(p.locator("#ov-state")).to_have_text("Пауза",timeout=30000)
    assert not errors, errors
    p.close()
    print(seed, 'reading, week, websocket, pause OK', flush=True)


def fixtures(browser, url):
    """Synthetic contract edges. These are not events claimed to come from the engine."""
    p, errors, requests = start(browser)
    w = p.request.get(url+"/api/world").json()
    w.update(world_id="fixture-A", date="2019-04-01", now_minutes=129600)
    w["residents"][0]["diary"] = ["PRIVATEX"]
    w["residents"][0]["has_projects"] = True
    w["businesses"] = [dict(id=1, name="Мастерская", city="kyiv", owner=1,
                            owner_name=w["residents"][0]["name"], open=True)]
    items = []
    def news(route):
        route.fulfill(json=dict(date=w["date"],items=items, overview=dict(
            world_id=w["world_id"], seed=str(w["seed"]), publications=[])))
    p.route("**/api/world", lambda route: route.fulfill(json=w))
    p.route("**/api/news?*", news)
    p.route("**/api/news?*", lambda route: route.fulfill(status=503,json={"error":"fixture"}),times=1)
    p.goto(url+"/#/overview")
    expect(p.locator("#ov-status")).to_contain_text("Новости недоступны")
    p.locator("#ov-body [data-retry=news]").click()
    p.wait_for_selector(".ov-lead")
    expected = [error for error in errors if isinstance(error, tuple) and error[0]==503 and "/api/news?" in error[1]]
    assert len(expected)==1
    errors.remove(expected[0])
    expect(p.locator(".ov-lead")).to_contain_text("без новых историй")
    expect(p.locator('#ov-body [data-life="has_projects"]')).to_be_visible()
    p.locator("#ov-choose").click()
    p.locator("#ov-query").fill("#1")
    p.locator("[data-pick]").check()
    p.locator("#ov-apply").click()
    expect(p.locator(".ov-person")).to_have_count(1)

    def refresh():
        switched = p.evaluate("""async () => {
          const {R}=await import('/app/core/store.js');
          const was=R.world.value.world_id;
          await R.world.load();
          const switched=was!==R.world.value.world_id;
          // The page itself requests the new edition on a save switch.
          // A second synthetic load would race with its transient loading UI.
          if (!switched) await R.news.load();
          await new Promise(f=>requestAnimationFrame(()=>requestAnimationFrame(f)));
          return switched;
        }""")
        if not switched and p.locator('#ov-update').is_visible():
            p.locator('#ov-update').click()
        expect(p.locator('#ov-update')).to_be_hidden()
        expect(p.locator('#ov-body')).to_have_attribute("data-date", w["date"])
        stamp = p.evaluate("""async () => (await import('/app/core/store.js')).R.news.value.overview.world_id""")
        assert stamp == w["world_id"]

    w["residents"][0]["alive"]=False
    w["businesses"][0]["owner"]=2
    w["businesses"][0]["owner_name"]=w["residents"][1]["name"]
    w["digest"]="changed-owner"
    refresh()
    expect(p.locator(".ov-person")).to_contain_text("Нет в живых")
    expect(p.locator(".ov-lead")).not_to_contain_text("продана")
    p.locator('[data-mode="hero"]').click()
    expect(p.locator(".ov-portrait")).to_contain_text("Нет в живых")
    expect(p.locator(".ov-question")).not_to_contain_text("появится у героя")
    p.locator('[data-mode="world"]').click()

    def row(n, kind, title, body="", day="2019-04-01", who=2, firms=None):
        return dict(id=f"{n}-0",date=day,kind=kind,icon="",headline=title,body=body,
                    people=[who],businesses=firms or [],importance=3)
    items.extend([
        row(4,"company","Мастерская продана", "Цена сделки: 85 000 ₴",firms=[1]),
        row(3,"company","Открылась Мастерская",day="2019-03-12",who=1,firms=[1]),
        row(5,"culture","Текст <img src=x onerror=alert(1)>",who=4),
        row(6,"market","Индекс изменился",who=5),
        row(7,"secret","PRIVATEX",who=6), row(8,"culture","FUTUREX",day="2019-04-02"),
    ])
    p.locator("#ov-choose").click()
    p.locator("#ov-reset").click()
    p.locator("#ov-apply").click()
    refresh()
    expect(p.locator('.ov-lead,.ov-extra')).to_have_count(3)
    expect(p.locator('.ov-lead')).to_contain_text("Цена сделки: 85 000 ₴")
    expect(p.locator('.ov-lead')).to_contain_text("хронология, не причина")
    expect(p.locator('.ov-lead')).to_contain_text("Причина в записи не указана")
    expect(p.locator('.ov img')).to_have_count(0)
    assert all(s not in p.locator("#page-host").text_content() for s in ("PRIVATEX","FUTUREX"))
    expect(p.locator('.ov-lead > .ov-links [data-c="1"]')).to_be_visible()
    p.locator('.ov-lead [data-record="n3-0"] summary').click()
    expect(p.locator('[data-record="n3-0"] blockquote')).to_contain_text("Открылась Мастерская")
    items[:] = [dict(row(9,"company","Компания «Мастерская» закрылась",
                         "закончились деньги",firms=[1]),icon="📉")]
    refresh()
    expect(p.locator('.ov-lead')).to_contain_text("Причина в записи: закончились деньги")
    p.locator("#ov-choose").click()
    p.locator("#ov-query").fill("#2")
    p.locator("[data-pick]").check()
    p.locator("#ov-apply").click()
    w["world_id"]="fixture-B"
    items.clear()
    refresh()
    expect(p.locator('.ov-watch')).to_contain_text("0 из 5")
    expect(p.locator('.ov')).not_to_contain_text("закончились деньги")
    w["world_id"]="fixture-A"
    refresh()
    expect(p.locator('.ov-watch')).to_contain_text("1 из 5")
    expect(p.locator('[data-person="2"]')).to_be_visible()
    w.update(residents=[],businesses=[],world_id="fixture-empty")
    refresh()
    expect(p.locator('#ov-choose')).to_be_disabled()
    expect(p.locator('.ov-lead')).to_contain_text("нет жителей")
    assert not any('/api/resident/' in r for r in requests)
    assert not errors, errors
    p.close()
    print('fixtures: quiet, death, ownership, sale, closure, injection, switch, empty OK', flush=True)


def main():
    arg = argparse.ArgumentParser()
    arg.add_argument("mode", choices=["compare", "smoke", "measure", "fixtures"])
    arg.add_argument("--seeds", nargs="+", type=int, default=[7101, 7102])
    arg.add_argument("--screens", type=Path)
    arg.add_argument("--base-server", type=Path)
    args = arg.parse_args()
    with TemporaryDirectory() as temp, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"), args=["--disable-webgl"])
        print("Chromium", browser.version, flush=True)
        if args.mode == "compare":
            db = Path(temp) / "pick.db"
            make_world(db, 7101)
            with server(db) as url:
                compare(browser, url, args.screens)
        elif args.mode == "fixtures":
            db = Path(temp) / "fake.db"
            make_world(db, 7101)
            with server(db) as url:
                fixtures(browser, url)
        elif args.mode == "measure":
            measure(browser, Path(temp), args)
        else:
            for seed in args.seeds:
                db = Path(temp) / f"{seed}.db"
                make_world(db, seed)
                with server(db) as url:
                    smoke(browser, url, seed, args.screens if seed == args.seeds[0] else None)
        browser.close()


if __name__ == "__main__":
    main()
