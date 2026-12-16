"""Exercise the local R6 controller, not an HTML fixture. Python 3.11+, Playwright."""
import contextlib
from verify import audit
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright, expect

binary = Path(sys.argv[1]).resolve()
folder = Path(sys.argv[2])
folder.mkdir(exist_ok=True, parents=True)
seed = int(sys.argv[3])
errors = []


@contextlib.contextmanager
def serving(db, new):
    cmd = [str(binary), "--db", str(db)]
    if new:
        cmd.extend(["--new", str(seed)])
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as proc:
        try:
            url = proc.stdout.readline().strip()
            assert url.startswith("http://127.0.0.1:"), url
            def snapshot():
                stats=Path(f"/proc/{proc.pid}/status")
                return {line.split(":")[0]:int(line.split()[1]) for line in stats.read_text().splitlines()
                        if line.startswith(("VmRSS:", "VmHWM:"))} if stats.exists() else {}
            before=snapshot()
            yield url
            print(json.dumps({"memory_kib_host_only": {"new":new,"before":before,"after":snapshot()}}))
        finally:
            proc.terminate()


def count(db):
    with contextlib.closing(sqlite3.connect(db)) as c:
        return c.execute("SELECT count(*) FROM events WHERE kind='live'").fetchone()[0]


def ready(p):
    expect(p.locator(".desk")).to_be_visible(timeout=10000)


def action(p, text, result):
    p.get_by_role("button", name=text, exact=True).click()
    expect(p.locator("#status")).to_contain_text(result)
    ready(p)


def frame(p, stage, width):
    p.set_viewport_size({"width": width, "height": 980})
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
    p.screenshot(path=str(folder / f"{stage}-{width}.jpg"), type="jpeg", quality=82, full_page=True)


def step(p, minutes=1):
    p.fill("#step", str(minutes))
    action(p, "Вперёд", "Время мира")


def show(p, index=0):
    link = p.locator("article a").nth(index)
    link.focus()
    link.press("Enter")
    expect(p.locator("a.focus").first).to_contain_text("К программе")
    ready(p)


def back(p):
    p.locator("a.focus").first.press("Enter")
    expect(p.locator("article a").first).to_be_visible()
    ready(p)


def actor(p, index):
    p.select_option("#actor", index=index)
    ready(p)


def check_errors(p):
    p.route("**/control", lambda r: r.fulfill(status=503, body=""), times=1)
    p.click("#refresh")
    expect(p.locator("#status")).to_contain_text("Не удалось прочитать")
    expect(p.locator(".desk")).to_be_hidden()
    action(p, "Обновить", "Наблюдение")


def exercise(browser, db, url):
    p = browser.new_page(viewport={"width": 1440, "height": 980})
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.on("request", lambda r: None if r.url.startswith(url) else errors.append(r.url))
    assert p.request.post(url+"control", headers={"Origin": "http://other.invalid"},
                          data={"op": "view"}).status == 403
    p.goto(url)
    ready(p)
    expect(p.locator("#guide")).to_contain_text("Пока нет")
    frame(p, "empty", 390)
    check_errors(p)
    second = browser.new_page()
    second.goto(url)
    ready(second)
    assert count(db) == 0
    # Delay the first *actual* read, fetch a newer one, then release the old
    # response out of order. No mocked success or fake content.
    delayed = []
    p.route("**/control", lambda r: delayed.append((r, r.fetch())), times=1)
    p.click("#refresh")
    expect(p.locator("#status")).to_contain_text("Загрузка")
    p.wait_for_timeout(150)
    assert delayed
    second.fill("#title", "Свободный микрофон")
    second.select_option("#moderator", index=1)
    action(second, "Добавить в программу", "Запланировано")
    action(p, "Обновить", "Наблюдение")
    old, response = delayed.pop()
    old.fulfill(response=response)
    p.wait_for_timeout(100)
    expect(p.locator("#guide")).to_contain_text("Свободный микрофон")
    show(p)
    action(p, "Начать эфир", "Выход в эфир")
    # Stale view from another tab, no silent second intervention.
    second.fill("#title", "Устаревший запрос")
    action(second, "Добавить в программу", "Мир изменился")
    assert count(db) == 2
    second.close()
    actor(p, 1)
    action(p, "Смотреть эфир", "Время занято")
    actor(p, 2)
    action(p, "Смотреть эфир", "Время занято")
    step(p)
    p.fill("#message", "<b>Только текст</b>")
    p.locator("#message").press("Enter")
    expect(p.locator("#status")).to_contain_text("Опубликовано")
    expect(p.locator("#guide .line b")).to_have_count(0)
    expect(p.locator("#guide")).to_contain_text("<b>Только текст</b>")
    actor(p, 0)
    p.fill("#message", "Первый куплет на фортепиано")
    action(p, "Отправить", "Опубликовано")
    step(p)
    actor(p, 1)
    p.get_by_role("button", name="Клип №").last.click()
    expect(p.locator("#status")).to_contain_text("Клип сохранён")
    ready(p)
    for width in (390, 768, 1440):
        frame(p, "live", width)
    step(p)
    action(p, "Убрать и запретить писать", "Сообщение убрано")
    expect(p.locator("#guide")).not_to_contain_text("Только текст")
    actor(p, 2)
    p.fill("#message", "Не пройдёт")
    action(p, "Отправить", "Нет доступа")
    back(p)
    actor(p, 4)
    p.fill("#title", "Вечер акустики")
    action(p, "Добавить в программу", "Запланировано")
    show(p)
    action(p, "Начать эфир", "Выход в эфир")
    back(p)
    show(p, 1)
    actor(p, 1)
    action(p, "Перейти: Вечер акустики", "Переход подтверждён")
    expect(p.locator("#guide")).to_contain_text("Вечер акустики")
    back(p)
    show(p, 1)
    step(p, 17)
    expect(p.locator("#guide")).to_contain_text("ЗАВЕРШЁН")
    actor(p, 3)
    action(p, "Смотреть запись", "Время занято")
    step(p, 3)
    expect(p.locator("#guide")).to_contain_text("Запись · 1")
    frame(p, "archive", 768)
    program=p.evaluate("async () => (await (await fetch('/control',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({op:'view'})})).json()).program")
    report=audit(db,program)
    (folder/"trace.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
    # A clip must not be treated as one extra completed playback.
    program["shows"][1]["audience"]["replay_unique"]+=1
    try:
        audit(db,program)
    except AssertionError:
        pass
    else:
        raise AssertionError("clip counted as a replay")
    p.close()


with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    db = Path(tmp) / "r6.db"
    browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"), headless=True)
    print("Chromium", browser.version, "seed", seed)
    with serving(db, True) as url:
        exercise(browser, db, url)
    n = count(db)
    with serving(db, False) as url:
        p = browser.new_page()
        p.goto(url)
        ready(p)
        show(p, 1)
        expect(p.locator("#guide")).to_contain_text("Запись · 1")
        expect(p.locator("#guide")).not_to_contain_text("Только текст")
        expect(p.locator("#guide")).to_contain_text("Первый куплет на фортепиано")
        assert count(db) == n
        action(p, "Закрыть запись и клипы", "Доступ к записи")
        expect(p.locator("#guide")).not_to_contain_text("Первый куплет на фортепиано")
        assert count(db) == n + 1
        p.close()
    browser.close()
    assert not errors, errors
    print(json.dumps({"seed":seed,"before_restart":n,"after_revoke":count(db),"errors":errors}))
