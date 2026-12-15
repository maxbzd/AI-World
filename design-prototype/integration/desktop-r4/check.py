"""Desktop R4 integration test, Linux. Run only on a fresh trusted build."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
from urllib.parse import urlparse
from urllib.request import ProxyHandler, Request, build_opener

from playwright.sync_api import expect, sync_playwright

if not __debug__:
    raise SystemExit("Run without -O; checks use assertions.")
cli = argparse.ArgumentParser(description=__doc__)
cli.add_argument("build", type=Path, help="Folder containing start.sh, source/ and game/")
cli.add_argument("--browser", help="Optional path to Chromium")
cli.add_argument("--manifest", type=Path, default=Path(__file__).with_name("SHA256SUMS.txt"))
cli.add_argument("--shots", type=Path, help="Optional new directory for local test screenshots")
args = cli.parse_args()
build = args.build.resolve()
assert (build / "game/AIWorld").is_file()
assert (build / "start.sh").is_file()
if args.shots:
    args.shots.mkdir(parents=True, exist_ok=False)
assets = {}
for line in args.manifest.read_text().splitlines():
    sha, rel = line.split()
    assert rel.startswith(("app/ui/", "viewer/")) and ".." not in rel
    staged = "menu/" + rel[7:] if rel.startswith("app/ui/") else rel
    for root, name in (("source", rel), ("game", staged)):
        assert hashlib.sha256((build / root / name).read_bytes()).hexdigest() == sha, name
    url = "/" + staged.removeprefix("viewer/")
    assert url not in assets
    assets[url] = sha
assert {"/menu/foyer-motion.js", "/app/css/act-motion.css", "/app/ui/world-motion.js",
        "/places.js"}.issubset(assets)
assert len(assets) >= 63
expect.set_options(timeout=20000)

# Observe actual intro nodes across navigation and sample live Web Animations
# after real input. Never replace timers, an animation method or any game API.
OBSERVE = """
(() => {
  const seen = new Set();
  const sample = () => {
    for (const a of document.getAnimations()) {
      const id = a.id.split('-')[0];
      if (!['foyer', 'flow', 'wm'].includes(id) || seen.has(id) || a.playState !== 'running') continue;
      seen.add(id);
      console.debug('motion:' + id);
    }
  };
  document.addEventListener('click', () => {
    requestAnimationFrame(() => {
      sample();
      requestAnimationFrame(sample);
    });
  }, true);
  const check = el => {
    for (const s of ['.opening-foyer', '.world-opening', 'html.launch-seam', '.world-arrival'])
      if (el.matches?.(s) && !seen.has(s)) { seen.add(s); console.debug('saw:' + s); }
  };
  new MutationObserver(records => {
    for (const r of records) {
      if (r.type === 'attributes') check(r.target);
      else for (const el of r.addedNodes) if (el.nodeType === 1) check(el);
    }
  }).observe(document, {subtree:true, childList:true, attributes:true, attributeFilter:['class']});
})();
"""


def run(browser, scratch, width, height, mode, count):
    profile = scratch / "profile"
    profile.mkdir()
    settings = dict(mode="mock", keys={}, paid_ok=False, check_updates=False, idle_minutes=10)
    (profile / "settings.json").write_text(json.dumps(settings))
    (scratch / "game").symlink_to(build / "game", target_is_directory=True)
    shutil.copyfile(build / "start.sh", scratch / "start.sh")
    env = dict(HOME=str(scratch), XDG_DATA_HOME=str(scratch), AIWORLD_NO_BROWSER="1",
               PATH="/usr/bin:/bin", LANG="C.UTF-8")
    child = subprocess.Popen(["bash", "start.sh"], env=env, cwd=scratch,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = ctx = page = None
    issues, observed, posts, effects = [], [], [], set()
    client = build_opener(ProxyHandler({}))

    def get(path, binary=False):
        request = Request(base + path, headers={"X-AIWorld": "1"})
        with client.open(request, timeout=30) as response:
            assert urlparse(response.url).netloc == urlparse(base).netloc
            return response.read() if binary else json.load(response)

    def route(rt):
        req = rt.request
        url = urlparse(req.url)
        if url.scheme == "http" and url.netloc == urlparse(base).netloc:
            if req.method in ("GET", "HEAD"):
                return rt.continue_()
            if req.method == "POST" and re.fullmatch(
                    r"/app/api/(?:heartbeat|worlds|studio/[^/]+/(?:prepare|start))", url.path):
                posts.append(url.path)
                return rt.continue_()
        issues.append((req.method, url.path))
        rt.abort()

    def start_count():
        return sum(p.endswith("/start") for p in posts)

    def shot(name):
        if args.shots:
            # Focus moves before the modal finishes opening. Capture its settled state.
            page.mouse.move(width - 2, 2)
            page.evaluate("document.fonts.ready")
            page.wait_for_timeout(650)
            page.screenshot(path=args.shots / f"{mode}-{name}.jpg", quality=90)

    def dialog(d):
        issues.append(("Unexpected system dialog", d.type))
        d.dismiss()

    def menu(key):
        el("#play-open").click()
        expect(el("#play-menu[open]")).to_be_visible()
        el(f"#nav [data-nav={key}]").click()

    def response(r):
        if r.status >= 400 and urlparse(r.url).path != "/favicon.ico":
            issues.append((r.status, urlparse(r.url).path))

    try:
        for _ in range(200):
            assert child.poll() is None
            for file in (profile / "logs").glob("*.log"):
                match = re.search(r"\bon port (\d+)", file.read_text(errors="replace"))
                if match:
                    base = "http://127.0.0.1:" + match[1]
            if base:
                break
            time.sleep(0.1)
        assert base and get("/app/api/ping")["pid"] == child.pid
        state = get("/app/api/state")
        assert state["mode"] == "mock" and Path(state["data_dir"]).resolve() == profile.resolve()
        assert not any(state[k] for k in ("n_worlds", "n_minds", "check_updates"))
        for path, sha in assets.items():
            assert hashlib.sha256(get(path, True)).hexdigest() == sha, path
        print(f"PASS {mode} {width}×{height}: {len(assets)} files, sources + game + HTTP", flush=True)
        ctx = browser.new_context(viewport=dict(width=width, height=height), locale="ru-RU",
                                  reduced_motion="reduce" if mode == "reduced" else "no-preference",
                                  service_workers="block")
        ctx.route("**/*", route)
        ctx.add_init_script(script=OBSERVE)
        page = ctx.new_page()
        page.set_default_timeout(20000)
        page.on("console", lambda m: observed.append(m.text[4:]) if m.text.startswith("saw:") else None)
        page.on("console", lambda m: effects.add(m.text[7:]) if m.text.startswith("motion:") else None)
        page.on("response", response)
        page.on("pageerror", lambda e: issues.append(str(e)[:200]))
        page.on("dialog", dialog)
        el = page.locator
        page.goto(base)
        expect(el(".menu [data-go=new]")).to_be_visible()
        assert urlparse(page.url).path == "/menu/"
        el(".menu [data-go=new]").click()
        el("#nw-name").fill("Новый мир")
        el("#nw-n").fill(str(count))
        el(".create-grid summary").click()
        el("#nw-seed").fill("2052")
        el("#nw-go").click()
        expect(el(".st-roster-title sup")).to_have_text(str(count))
        assert page.evaluate("document.documentElement.classList.contains('foyer-still')") == (mode == "reduced")
        el('.st-list [data-pick="17"]').click()
        name = "Мира Лис"
        el("#studio [data-k=name]").fill(name)
        expect(el(".st-identity h1")).to_have_text(name)
        launch = el("[data-do=start]")
        launch.click()
        no = el("#st-decision [data-answer=no]")
        expect(no).to_be_focused()
        shot("decision")
        if mode == "reduced":
            page.keyboard.press("Enter")
        else:
            no.click()
        expect(el("#st-decision")).to_have_count(0)
        expect(launch).to_be_focused()
        expect(el("#studio [data-k=name]")).to_have_value(name)
        assert start_count() == 0 and ".world-opening" not in observed
        launch.click()
        with page.expect_response(lambda r: r.request.method == "POST" and
                                  urlparse(r.url).path.endswith("/start"), timeout=60000) as started:
            el("#st-decision [data-answer=yes]").click()
        assert started.value.ok
        people = started.value.request.post_data_json["people"]
        assert len(people) == count and any(p["id"] == 17 and p["name"] == name for p in people)
        if mode == "skip":
            expect(el(".world-arrival[open]")).to_be_visible()
            page.keyboard.press("Escape")
        expect(el("#play-tabs")).to_be_visible()
        expect(el(".avp-node").first).to_be_visible()
        page.wait_for_function("!document.documentElement.classList.contains('launch-seam') && "
                               "!document.querySelector('.world-opening, .world-arrival')")
        assert page.evaluate("sessionStorage.getItem('aiworld.launch.v1')") is None
        expected = {".opening-foyer", ".world-opening", "html.launch-seam", ".world-arrival"}
        assert set(observed) == (set() if mode == "reduced" else expected), observed
        assert start_count() == 1
        world = get("/api/world")
        assert world["date"] == "2019-01-01" and len(world["residents"]) == count
        assert any(p["id"] == 17 and p["name"] == name for p in world["residents"])
        shot("scene")
        print(f"PASS {mode}: cancel 0, confirm 1, resident #17 retained, {count} residents, intro {observed}",
              flush=True)
        tabs = dict(overview=".avp-node", news="#nw-q", people="#pp-q", social=".rd-social",
                    chats=".rd-chats", business=".ec [data-go=people],#bz-view", rankings="#rk-lim",
                    stats="#cs-panel")
        assert el("#play-tabs a").evaluate_all("xs=>xs.map(a=>a.dataset.page)") == list(tabs)
        for key, selector in tabs.items():
            if key != "overview":
                el(f"#play-tabs [data-page={key}]").click()
            expect(el("#play-tabs [aria-current=page]")).to_have_attribute("data-page", key)
            expect(el(selector).first).to_be_visible()
            assert not el("#page-host .errbox:visible").count()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        el("#god").click()
        expect(el(".gw-back[open]")).to_be_visible()
        expect(el(".gw-tile")).to_have_count(17)
        page.keyboard.press("Escape")
        expect(el(".gw-back")).to_have_count(0)
        menu("settings")
        expect(el("#st-motion")).to_be_visible()
        menu("planet")
        el("#pl-list [data-id=berlin]").click()
        expect(el("#pl-card")).to_be_visible()
        shot("planet")
        assert effects == (set() if mode == "reduced" else {"foyer", "flow", "wm"}), effects
        print(f"PASS {mode}: observed animation layers {sorted(effects)}", flush=True)
        prior = len(observed)
        menu("gamemenu")
        el(".menu [data-go=play]").click()
        expect(el("#play-tabs")).to_be_visible()
        expect(el(".avp-node").first).to_be_visible()
        page.wait_for_timeout(450)
        assert get("/api/world") == world
        assert not set(observed[prior:]) and start_count() == 1 and not issues, (observed, posts, issues)
        print(f"PASS {mode}: 8 tabs, God, settings, planet, Continue; no replay, no other game writes",
              flush=True)
    except Exception:
        print("Diagnostics:", mode, posts, observed, sorted(effects), issues, flush=True)
        if page and not page.is_closed():
            shot("failure")
        raise
    finally:
        if ctx:
            ctx.close()
        if child.poll() is None:
            child.terminate()
        child.wait(timeout=10)


with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=args.browser, headless=True,
                                 args=["--disable-dev-shm-usage", "--disable-gpu"])
    try:
        for test in ((1440, 900, "normal", 500), (1366, 768, "skip", 125), (1024, 576, "reduced", 125)):
            with tempfile.TemporaryDirectory(prefix="aiw-r4-") as scratch:
                run(browser, Path(scratch), *test)
    finally:
        browser.close()
