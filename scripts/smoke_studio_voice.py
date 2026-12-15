"""Linux + OpenSSL + Playwright, unmodified desktop build, no external providers.

python scripts/smoke_studio_voice.py target/release/AIWorld --baseline /tmp/base/AIWorld
CHROMIUM points at a local executable. The only audio source is a generated tone.
"""
import argparse
import json
import os
import re
import ssl
import subprocess
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import expect, sync_playwright

from studio16_cases import FIRST, SECOND, VOICE_KEY, desktop

# Synthetic phrases only. The local server returns these strings, without doing
# any recognition. One deliberate substitution checks that the metric can fail.
SPEECH = [
    ("multi", "Марта Зарічна", "Марта Зарічна, 27 років, записує трамваї. Нет, поправка: 29.", "поправка: 29"),
    ("ru", "Вера Снежная", "Вера Снежная: 250 евро и 7300 гривен. Итог не пересчитывай.", ""),
    ("uk", "Юлія Мідна", "Юлія Мідна, 44 роки, настроює старовинні клавесини.", ""),
    ("multi", "Леся Мост", "Леся Мост приехала из Праги до Києва у 2016 році. Точніше, у 2017.", "Точніше, у 2017"),
    ("ru", "Нина Песочная", "Нина Песочная, 38 лет. После утраты хочет уединения, диагнозов не добавляй.", ""),
]
MIC = """
  window.mic = { mode: 'ok', tracks: [], open() {
    return this.tracks.filter(t => t.readyState === 'live').length;
  }};
  Object.defineProperty(navigator, 'mediaDevices', { value: {
    getUserMedia: async constraints => {
      if (constraints.video || !constraints.audio) throw Error('Unexpected media');
      if (mic.mode === 'deny') throw new DOMException('denied', 'NotAllowedError');
      if (mic.mode === 'delay') await new Promise(r => setTimeout(r, 600));
      mic.ctx ||= new AudioContext();
      await mic.ctx.resume();
      const target = mic.ctx.createMediaStreamDestination();
      const tone = mic.ctx.createOscillator();
      tone.connect(target);
      tone.start();
      setTimeout(() => tone.stop(), 1500);
      mic.tracks.push(...target.stream.getTracks());
      return target.stream;
    }
  }});
"""


class LocalOnly(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_CONNECT(self):
        # No forwarding: an ephemeral fixture certificate is trusted only by
        # the child process, never installed in the OS or the browser.
        if self.path != "api.deepgram.com:443":
            self.server.failures.append("unexpected host")
            self.send_error(403)
            return
        self.send_response(200)
        self.end_headers()
        with self.server.tls.wrap_socket(self.connection, server_side=True) as sock:
            VoiceFixture(sock, self.client_address, self.server)


class VoiceFixture(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        server = self.server
        url = urlparse(self.path)
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        if (url.path != "/v1/listen" or self.headers["Authorization"] != "Token " + VOICE_KEY
                or self.headers["Content-Type"] != "audio/webm" or not raw.startswith(b"\x1aE\xdf\xa3")
                or len(raw) < 80):
            server.failures.append("invalid synthetic request")
        server.seen.append(parse_qs(url.query))
        status, transcript, delay = server.status, server.text, server.delay
        if delay:
            time.sleep(delay)
        payload = {"results": {"channels": [{"alternatives": [{"transcript": transcript}]}]}}
        data = json.dumps(payload if status == 200 else {"error": VOICE_KEY}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@contextmanager
def voice_fixture(folder):
    cert, key = folder / "fixture.pem", folder / "fixture-key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-keyout", str(key), "-out", str(cert), "-subj", "/CN=api.deepgram.com",
                    "-addext", "subjectAltName=DNS:api.deepgram.com",
                    "-addext", "basicConstraints=critical,CA:FALSE"],
                   check=True, stderr=subprocess.DEVNULL)
    server = ThreadingHTTPServer(("127.0.0.1", 0), LocalOnly)
    server.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.tls.load_cert_chain(cert, key)
    server.seen, server.failures, server.status, server.text, server.delay = [], [], 200, "", 0
    Thread(target=server.serve_forever, daemon=True).start()
    env = {name: f"http://127.0.0.1:{server.server_port}"
           for name in ["ALL_PROXY", "all_proxy", "HTTPS_PROXY", "https_proxy"]}
    env["SSL_CERT_FILE"] = str(cert)
    try:
        yield server, env
    finally:
        server.shutdown()
        server.server_close()


def api_checks(app):
    api, m, w = app.api, app.model, app.data
    prior = len(m.sent)
    voice = app.prefix + "dictation?admit=false&language=uk&revision=" + w["revision"]
    headers = {"Content-Type": "audio/webm", "X-Studio-Consent": "deepgram"}
    raw = b"\x1aE\xdf\xa3synthetic"
    api(voice, raw, 400)
    assert "Deepgram" in api(voice, raw, 400, headers)
    api(voice.replace("language=uk", "language=other"), raw, 400, headers)
    api(voice + "bad", raw, 409, headers)
    api(voice, raw * 350000, 413, headers)
    create, edit = app.prefix + "create-character", app.prefix + "chat"
    req = dict(model_id=app.models[SECOND], revision=w["revision"], id=w["next_id"], message="проверка")
    for msg in ("", "  ", "а" * 12001):
        api(create, dict(req, message=msg), 400)
    api(create, dict(req, model_id="gone"), 400)
    api(create, dict(req, revision="stale"), 409)
    chat = dict(model_id=app.models[FIRST], person=w["people"][0], message="текст", history=[],
                revision=w["revision"])
    api(edit, dict(chat, revision="stale"), 409)
    api(edit, dict(chat, scene={"locks": 3}), 400)
    assert len(m.sent) == prior
    for m.kind in ("substitution", "suffix"):
        assert "другую модель" in api(create, req, 502)
    for m.kind in ("truncated", "failed_json"):
        assert "Черновик не изменён" in api(create, req, 502)
    assert api(edit, dict(person=w["people"][0], history=[], message="", image_model="fixture"))["image"] == "synthetic-image"
    m.kind = "limited"
    assert "Лимит" in api(create, req, 502)
    m.kind = "forged"
    for path, value, lock in [("portrait.appearance.attractiveness", 60, "body.appearance"),
                              ("occupation", None, "occupation.schedule"),
                              ("portrait.history.childhood", "Подмена", "portrait.history")]:
        m.extra = {path: value}
        assert "Поле защищено" in api(edit, dict(chat, scene={"locks": [lock]}), 422)
    assert len(m.sent) == prior + 9
    # Simulate reconfiguration in a different tab. No call may be rerouted.
    api("settings", dict(custom=[dict(name=SECOND, model=SECOND, base_url="https://fixture.invalid/v1", rpm=20)]))
    changed = api(app.prefix + "prepare", {"offline": True})["editors"]
    assert len(changed) == 1 and changed[0]["confirm"] and changed[0]["id"] != req["model_id"]
    api(create, req, 400)
    assert "подтвердите" in api(create, dict(req, model_id=changed[0]["id"]), 400)
    assert len(m.sent) == prior + 9
    app.setup()
    m.kind = "full"
    print("API: consent/key/language/size, old revision, unknown model, bad locks, substitution, 429, 3 protected paths")


def words(expected, actual, name, correction):
    return (name in actual, re.findall(r"\d+", expected) == re.findall(r"\d+", actual),
            bool(correction and correction in actual))


def extra_cases(app):
    """Independent worlds: validate provider transport, not truth of its prose."""
    jobs = ["Архивист трамвайных звуков", "", "Настроювачка старовинних клавесинів",
            "Архивист городских шумов", "Архивист звука"]
    for i, (_, name, message, _) in enumerate(SPEECH):
        w = app.world(16100 + i)
        app.model.kind = "question" if i == 1 else "extra"
        app.model.extra = dict(name=name, age=[29, 30, 44, 35, 38][i], profession=jobs[i])
        request = dict(message=message, revision=w["revision"], id=w["next_id"],
                       model_id=app.models[SECOND], fill_missing=True)
        data = app.api(app.prefix + "create-character", request)
        assert data["calls"] == 1 and app.model.sent[-1][1]["message"] == message
        if i == 1:
            assert data["person"] is None and "сумму" in data["reply"]
        else:
            person = data["person"]
            assert person["name"] == name and person["profession"] == jobs[i]
            assert person["age"] == app.model.extra["age"] and person["city"] == "kyiv"
            if i == 3:
                assert "2017" in person["portrait"]["history"]["turning_points"][0]
            if i == 4:
                assert "диагноз" not in person["portrait"]["biography"].lower()
        assert app.api(app.prefix + "prepare", {"offline": True})["people"] == w["people"]
    app.model.kind = "full"
    print("Extra 5 worlds: 4 structural previews + currency clarification; no automatic changes")


def browser_checks(app, server, page, shots):
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("dialog", lambda d: d.accept())
    page.add_init_script(MIC)
    page.set_default_timeout(8000)
    page.set_viewport_size({"width": 1440, "height": 940})
    page.goto(app.ui)
    el = page.locator
    m = app.model
    create = el("[data-do=create]")
    panel = el("dialog[open]")
    area = panel.get_by_label("Описание нового героя")
    chat = el(".st-chat")
    text = chat.get_by_label("Сообщение соавтору")
    start = lambda root: root.locator("[data-voice=start]")
    send = lambda root: root.locator("[data-voice=send]")
    cancel = lambda root: root.locator("[data-voice=cancel]")
    note = lambda root: root.locator(".studio-voice [role=status]")
    trigger = lambda action: panel.locator(f"[data-tool={action}]").click()

    def snapshot(name):
        if shots:
            shots.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=shots / f"{name}.jpg", type="jpeg", quality=78)

    def capture(root, language):
        n = len(server.seen)
        root.get_by_label("Язык диктовки").select_option(language)
        start(root).click()
        expect(note(root)).to_contain_text("Идёт запись")
        assert page.evaluate("mic.open()") == 1
        # A busy renderer may advance wall time before a single audio frame.
        page.evaluate("mic.recordingStart=mic.ctx.currentTime")
        page.wait_for_function("mic.ctx.currentTime-mic.recordingStart >= .32")
        root.locator("[data-voice=stop]").click()
        expect(send(root)).to_be_visible()
        assert not page.evaluate("mic.open()") and len(server.seen) == n

    create.click()
    expect(panel.get_by_label("Распознавание речи")).to_have_value("local")
    expect(panel.locator('option[value=deepgram]')).to_be_disabled()
    expect(start(panel)).to_be_disabled()
    expect(note(panel)).to_contain_text("Выберите установленный")
    area.fill("Мой начатый черновик")
    trigger("exit")
    expect(el(".st-bar [role=status]")).to_contain_text("на устройстве")
    page.goto(app.base + "/menu/#settings")
    el('[data-section="#deepgram"]').click()
    el("#deepgram summary").click()
    el("#dg-key").fill(VOICE_KEY)
    el("#sv").click()
    expect(el("#dg-state")).to_have_text("Ключ на сеанс")
    expect(el("#dg-key")).to_have_value("")
    assert VOICE_KEY not in json.dumps(app.api("settings"))
    page.goto(app.ui)
    create.click()
    expect(area).to_have_value("Мой начатый черновик")
    page.evaluate("mic.mode='deny'")
    start(panel).click()
    expect(note(panel)).to_contain_text("Нет доступа")
    expect(area).to_have_value("Мой начатый черновик")
    page.evaluate("mic.mode='delay'")
    start(panel).click()
    cancel(panel).click()
    page.wait_for_timeout(750)
    assert not page.evaluate("mic.open()")
    page.evaluate("mic.mode='ok'")
    start(panel).click()
    expect(note(panel)).to_contain_text("Идёт запись")
    trigger("exit")
    page.wait_for_function("!mic.open()")
    create.click()
    capture(panel, "uk")
    cancel(panel).click()
    assert not server.seen
    capture(panel, "multi")
    server.status = 429
    send(panel).click()
    expect(note(panel)).to_contain_text("лимит")
    expect(area).to_have_value("Мой начатый черновик")
    assert VOICE_KEY not in panel.inner_text()
    server.status = 200
    print("Browser: missing key, restore, denied permission, late grant, close, stop, cancel, HTTP 429")
    metrics = []
    for i, (language, name, phrase, correction) in enumerate(SPEECH):
        n = len(m.sent)
        area.fill("")
        server.text = phrase
        capture(panel, language)
        if not i:
            snapshot("01-before-upload")
        send(panel).click()
        expect(note(panel)).to_contain_text("Проверьте имена")
        actual = area.input_value()
        assert actual == phrase and len(m.sent) == n
        hints = ["ru", "uk"] if language == "multi" else [language]
        assert server.seen[-1] == dict(model=["nova-3"], language=["multi"], language_hint=hints,
                                       smart_format=["true"], mip_opt_out=["true"])
        metrics.append(words(phrase, actual, name, correction))
        if i == 1:
            m.kind = "question"
            trigger("draft-model")
            expect(panel.locator(".st-draft-note")).to_contain_text("сумму")
            assert not panel.locator("[data-tool=draft-add]").count()
    assert tuple(map(sum, zip(*metrics))) == (5, 5, 2)
    assert words(SPEECH[0][2], "Марта Заречная, 27.", SPEECH[0][1], SPEECH[0][3]) == (False, False, False)
    print("Mock ASR transport only: names 5/5, number sequences 5/5, corrections 2/2; damaged control 0/3")
    area.fill("")
    server.text = SPEECH[0][2].replace("Зарічна", "Заречная")
    capture(panel, "multi")
    send(panel).click()
    expect(area).to_have_value(server.text)
    area.fill(SPEECH[0][2])
    panel.get_by_label("Модель создания").select_option(app.models[SECOND])
    m.kind = "missing"
    trigger("draft-model")
    expect(panel.locator(".st-draft-note")).to_contain_text("Черновик не изменён")
    panel.locator("[data-fill]").check()
    trigger("draft-model")
    expect(panel.locator("[data-tool=draft-add]")).to_be_visible()
    expect(panel).to_contain_text("обращений: 2")
    assert all(model == SECOND and ctx["message"] == SPEECH[0][2] for model, ctx in m.sent[-3:])
    assert len(app.api(app.prefix + "prepare", {"offline": True})["people"]) == 5
    snapshot("02-complete-preview")
    trigger("draft-discard")
    assert not panel.locator("[data-tool=draft-add]").count()
    trigger("exit")
    expect(el("sup")).to_have_text("5")
    create.click()
    m.kind = "full"
    trigger("draft-model")
    expect(panel.locator("[data-tool=draft-add]")).to_be_visible()
    area.fill("Исправленное описание")
    expect(panel.locator("[data-tool=draft-add]")).to_be_disabled()
    area.fill(SPEECH[0][2])
    trigger("draft-model")
    trigger("draft-add")
    expect(el("sup")).to_have_text("6")
    expect(el("[data-k=age][type=number]")).to_have_value("29")
    assert chat.get_by_label("Модель правок").input_value() == app.models[FIRST]
    el("[data-k=name]").fill("Марта Власна")
    el("[data-lock=name]").click()
    el("[data-path=age]").click()
    bio = el('[data-k="portrait.biography"]').input_value()
    server.text = "Последняя поправка: 31, остальное не менять."
    capture(chat, "ru")
    send(chat).click()
    expect(note(chat)).to_contain_text("Проверьте имена")
    assert text.input_value().endswith(server.text)
    chat.locator("form button").click()
    expect(el("[data-do=apply]")).to_be_visible()
    assert m.sent[-1][0] == FIRST and m.sent[-1][1]["scope"] == "age"
    snapshot("03-edit-locked-name")
    el("[data-do=apply]").click()
    expect(el("[data-k=age][type=number]")).to_have_value("31")
    expect(el("[data-k=name]")).to_have_value("Марта Власна")
    expect(el('[data-k="portrait.biography"]')).to_have_value(bio)
    assert not el("[data-do=apply]").count()
    el("[data-do=chat]").click()
    el("[data-do=scope-clear]").click()
    text.fill("Только этот черновик")
    start(chat).click()
    expect(note(chat)).to_contain_text("Идёт запись")
    el("[data-pick='1']").click()
    assert not page.evaluate("mic.open()")
    expect(text).to_have_value("")
    server.text, server.delay = "Поздняя расшифровка", .7
    capture(chat, "uk")
    send(chat).click()
    expect(note(chat)).to_contain_text("распознаёт")
    page.wait_for_timeout(150)
    el("[data-pick='6']").click()
    page.wait_for_timeout(900)
    expect(text).to_have_value("Только этот черновик")
    server.delay = 0
    m.kind = "late"
    text.fill("поправка в другом герое")
    chat.locator("form button").click()
    el("[data-pick='1']").click()
    el("[data-pick='6']").click()
    page.wait_for_timeout(900)
    assert not el("[data-do=apply]").count()
    expect(text).to_have_value("поправка в другом герое")
    expect(el(".st-bar [role=status]")).to_contain_text("на устройстве")
    page.reload()
    expect(el("[data-k=name]")).to_have_value("Марта Власна")
    expect(el("[data-k=age][type=number]")).to_have_value("31")
    expect(el("[data-lock=name]")).to_have_attribute("aria-pressed", "true")
    expect(text).to_have_value("поправка в другом герое")
    create.click()
    expect(area).to_have_value("")
    assert panel.get_by_label("Модель создания").input_value() == app.models[SECOND]
    trigger("exit")
    assert app.api("settings")["n_minds"] == 2
    assert not errors, errors
    assert not server.failures, server.failures
    print("Browser: correction, model selection, opt-in fill, reject/retry, locks, scoped edit, late ASR/LLM, restore")


def run(args):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        data = root / "data"
        data.mkdir()
        with desktop(args.baseline or args.exe, data) as old:
            w = old.world(16071)
            old.api(old.prefix + "start", dict(people=w["people"], revision=w["revision"], photos={}))
            before = old.api("state")["world"]
        with voice_fixture(root) as (server, env), desktop(args.exe, data, env) as app:
            app.api(f"worlds/{before['id']}/open", {})
            after = app.api("state")["world"]
            assert (before["id"], before["date"], before["residents"]) == (after["id"], after["date"], after["residents"])
            admit = app.api(f"studio/{before['id']}/prepare", dict(offline=True, admit=True))
            assert admit["people"] == [] and admit["next_id"] == 6
            print("Reopened", "base" if args.baseline else "same-version", "save; admitted editor preserves five residents")
            app.setup()
            extra_cases(app)
            app.world(16072)
            api_checks(app)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM", "/usr/bin/chromium"),
                                             args=["--disable-dev-shm-usage", "--autoplay-policy=no-user-gesture-required"])
                try:
                    browser_checks(app, server, browser.new_page(), args.shots)
                finally:
                    browser.close()
            assert not any(VOICE_KEY.encode() in p.read_bytes() for p in data.rglob("*") if p.is_file())
            print("Deepgram fixture key not on disk; no browser JS errors or unexpected service requests")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exe")
    parser.add_argument("--baseline")
    parser.add_argument("--shots", type=Path)
    run(parser.parse_args())
