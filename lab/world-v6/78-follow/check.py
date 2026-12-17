"""Owner, registration and audit journeys for #78. Real, temporary local R6 only."""
import argparse
from collections import Counter
from contextlib import contextmanager, closing
from datetime import datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import tempfile
import time
from urllib.request import Request, urlopen

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]
ROUTE = "/api/people/follow"
SECRET = "НЕ_ПЕРЕНОСИТЬ_ИЗ_ДНЕВНИКА"
TOPICS = {
    "job": "work", "hired": "work", "quit": "work",
    "move": "home", "district": "home", "home": "home",
    "draft": "project", "published": "project", "released": "project",
    "dating": "pair", "married": "pair", "separated": "pair",
    "died": "life", "revived": "life",
}


@contextmanager
def desktop(exe):
    with tempfile.TemporaryDirectory(prefix="follow78-") as tmp:
        home = Path(tmp)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        (home / "settings.json").write_text('{"mode":"mock","check_updates":false}')
        env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR") if k in os.environ}
        env.update(HOME=tmp, APPDATA=tmp, LOCALAPPDATA=tmp, AIWORLD_HOME=str(ROOT),
                   AIWORLD_NO_BROWSER="1", AIWORLD_MIND="mock", HTTPS_PROXY="http://127.0.0.1:1",
                   NO_PROXY="127.0.0.1,localhost")

        def api(path, body=None):
            data = json.dumps(body).encode() if body is not None else None
            req = Request(base + path, data, {"X-AIWorld": "1", "Content-Type": "application/json"})
            with urlopen(req, timeout=180) as response:
                return json.load(response)

        cmd = [str(Path(exe).resolve()), "--data", tmp, "--port", str(port), "--no-browser"]
        with subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.DEVNULL, env=env) as proc:
            try:
                for _ in range(200):
                    try:
                        if api("/app/api/ping")["pid"] == proc.pid:
                            break
                    except OSError:
                        time.sleep(0.1)
                else:
                    raise RuntimeError("Desktop failed to start")
                with sync_playwright() as pw:
                    b = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"),
                                           args=["--disable-dev-shm-usage"])
                    print("Chromium", b.version, flush=True)
                    yield b, base, api, home
                    b.close()
            finally:
                proc.terminate()


def create(api, n, seed):
    key = api("/app/api/worlds", dict(name=f"Собственное время {seed}", seed=seed, residents=n))["id"]
    w = api("/api/world")
    assert w["world_id"] == key and len(w["residents"]) == n
    return w


def page(browser, base, width):
    context = browser.new_context(viewport={"width": width, "height": 844 if width == 390 else 900},
                         reduced_motion="reduce")
    p = context.new_page()
    p.set_default_timeout(15000)
    errors, urls = [], []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.on("console", lambda m: errors.append(m.text) if m.type == "error" and
         "Failed to load resource" not in m.text else None)
    p.on("request", lambda r: urls.append(r.url.removeprefix(base)))
    p.goto(base + "/#/people")
    p.wait_for_selector("#pp-q")
    p.evaluate("document.fonts.ready")
    return p, errors, urls


def save(p, label):
    p.press("#pp-save", "Enter")
    p.fill("#pp-label", label)
    p.press("#pp-label", "Enter")
    assert p.input_value("#pp-group") == label


def settle(p):
    p.evaluate("() => new Promise(done => requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))")


def shot(p, folder, name):
    if folder:
        folder.mkdir(parents=True, exist_ok=True)
        p.screenshot(path=folder / (name + ".jpg"), type="jpeg", quality=88)


def marks(p):
    return p.evaluate("Object.entries(localStorage).filter(([k])=>k.startsWith('aiw.follow.v1:')).sort()")


def opened(p, urls, btn="#pp-follow"):
    start = len(urls)
    begin = time.perf_counter()
    with p.expect_response("**" + ROUTE) as response:
        p.press(btn, "Enter")
    assert response.value.ok, response.value.status
    data = response.value.json()
    p.wait_for_selector("#pf-stream")
    settle(p)
    elapsed = int((time.perf_counter() - begin) * 1000)
    calls = urls[start:]
    assert calls.count(ROUTE) == 1 and not any("/api/resident/" in u for u in calls), calls
    assert p.eval_on_selector(".pf-dialog", "d=>d.open && d.scrollWidth <= d.clientWidth+1")
    assert p.eval_on_selector("#pf-stream", "n=>n.clientHeight>80 && n.scrollWidth<=n.clientWidth+1")
    assert elapsed < 60000 and SECRET not in p.inner_text(".pf-dialog") and SECRET not in json.dumps(data, ensure_ascii=False)
    return data, elapsed, calls


def subject(f):
    for key in ("company", "role", "work", "project", "city", "district"):
        if key in f:
            return f[key]


def journal(db, ids, now):
    # An independent, forward pass over all source records, not the public API.
    # Rebuild completion from both parties' accepted contributions, not from
    # the server projection's "last action + terminal registry" rule.
    tasks, receipts, missing, expected, future = {}, [], [], 1, 0
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro", uri=True)) as c:
        for seq, at, event, text in c.execute("SELECT seq,t,kind,payload FROM events ORDER BY seq"):
            if seq > expected:
                missing.extend(range(expected, seq))
            expected = seq + 1
            if at > now:
                future += 1
            if event not in ("effects", "action_resolved", "work_monthly", "status_lost", "god", "died"):
                continue
            payload = json.loads(text)
            who = payload.get("id")

            def emit(kind, people, item=None):
                if at <= now and ids.intersection(people):
                    receipts.append((seq, at, kind, tuple(people), item, event))

            def project(i, data, op):
                if op == "set_job":
                    emit("job", [i], data.get("profession"))
                elif op == "employ":
                    emit("hired", [i], data["business"])
                elif op == "move_to":
                    emit("district", [i], data["district"])
                elif op == "move_city":
                    emit("move", [i], data["city"])
                elif op in ("move_into_property", "quit", "kill", "revive"):
                    emit(dict(move_into_property="home", quit="quit", kill="died", revive="revived")[op], [i])
                elif op == "couple" and data["status"] in ("married", "dating"):
                    emit(data["status"], [i, data["with"]])
                elif op == "uncouple":
                    emit("separated", [i, data["with"]])
                elif op == "initiative" and "Save" in data["record"]:
                    card = data["record"]["Save"]["card"]
                    if card["stage"] == "published":
                        emit("published", [n for n in (card["owner"], card.get("partner")) if n], card["id"])

            if event == "god":
                for target in payload["targets"]:
                    for op in payload["ops"]:
                        project(target, op, op["op"])
            elif event == "work_monthly" and payload.get("finished_quality") is not None:
                emit("released", [who], payload["work"])
            elif event == "status_lost":
                emit("move", [who], payload["city"])
            elif event == "died":
                emit("died", [who])
            elif event in ("effects", "action_resolved"):
                for act in payload.get("actions", [payload]):
                    if not act.get("ok", True):
                        continue
                    a = act.get("primitive", {})
                    if a.get("kind") == "collaborate":
                        tasks[len(tasks)+1] = {who: 0, a["with"]: 0}
                    if a.get("kind") == "contribute":
                        task = tasks[a["project"]]
                        task[who] += a["minutes"]
                        if list(task.values()) == [120, 120]:
                            emit("draft", list(task), a["project"])
                    for i, effect in act.get("effects", []):
                        project(i, effect, effect["type"])
    return receipts, expected-1, missing, future


def measure(api, home, old, w, result):
    key = w["world_id"]
    owners = set(result["ids"])
    path = home / "worlds" / key / "world.db"
    assert path.exists()
    history, head, lost, pending = journal(path, owners, w["now_minutes"])
    floor = result["floor"]
    assert result["head"] == head and result["world_id"] == key and result["digest"] == w["digest"]
    assert result["missing"] == sum(i > floor for i in lost)
    assert result["scanned"] + result["missing"] == head - floor
    if floor == 0:
        assert pending == result["pending"]
    wanted = Counter(r for r in history if r[0] > floor)
    observed = Counter()
    for r in result["rows"]:
        assert r["date"] == (datetime(2019, 1, 1)+timedelta(minutes=r["t"])).strftime("%Y-%m-%d %H:%M")
        observed[r["seq"], r["t"], r["fact"]["kind"], tuple(r["people"]), subject(r["fact"]), r["source"]] += 1
    assert observed == wanted, (list((observed-wanted).items())[:3], list((wanted-observed).items())[:3])
    news = api("/api/news?limit=300&min=1")["items"]
    eligible = {"move": "home", "legal": "home", "love": "pair", "culture": "project", "death": "life"}
    traces = {(int(i["id"].split("-")[0]), eligible[i["kind"]], tuple(i["people"]))
              for i in news if i["kind"] in eligible}
    same_source = sum((s, TOPICS[k], ppl) in traces for s, _, k, ppl, _, _ in history)
    before = {p["id"]: (p["profession"], p["city"]) for p in old["residents"]}
    diff = sum(before[p["id"]] != (p["profession"], p["city"]) for p in w["residents"]
               if p["id"] in owners and p["id"] in before)
    hashed = json.dumps(sorted(history, key=str), separators=(",", ":")).encode()
    return dict(head=head, floor=floor, captured=observed.total(), overall=len(history),
                missed_earlier=len(history)-observed.total(), false_positives=(observed-wanted).total(),
                missing_inside=(wanted-observed).total(),
                news_same_seq_and_people=same_source, changed_endpoints=diff,
                kinds=dict(sorted(Counter(r[2] for r in history if r[0] > floor).items())),
                trace_sha256=sha256(hashed).hexdigest(), events_hash=w["digest"])


def audit(env, n, seed, days, shots=None):
    browser, base, api, home = env
    old = create(api, n, seed)
    key = old["world_id"]
    p, errors, urls = page(browser, base, 1440)
    label = f"Стартовый состав · {seed}"
    save(p, label)
    p.goto("about:blank")
    api("/api/run", {"days": days})
    w = api("/api/world")
    p.goto(base+"/#/people")
    p.select_option("#pp-group",label)
    assert not marks(p)
    data, elapsed, calls = opened(p, urls)
    assert set(data["ids"]) == {r["id"] for r in old["residents"]} and len(marks(p)) == 1
    stats = measure(api, home, old, w, data)
    stats.update(seed=seed, initial=n, days=days, actual=len(data["ids"]),
                 elapsed_ms=elapsed, requests=calls, compact_json_bytes=len(json.dumps(data,ensure_ascii=False,separators=(',',':')).encode()))
    assert not errors and not any("/api/resident/" in r for r in urls), (errors,urls[-10:])
    if shots and n == 1000:
        shot(p,shots,"thousand")
    p.keyboard.press("Escape")
    settle(p)
    again, _, _ = opened(p, urls)
    assert again == data and p.locator("#pf-stream article").count() == 0
    p.press("#pf-history","Enter")
    while p.locator("#pf-more").count():
        p.press("#pf-more","Enter")
    seqs = p.locator("[data-pf-seq]").evaluate_all("xs=>xs.map(x=>Number(x.dataset.pfSeq))")
    assert seqs == [r["seq"] for r in data["rows"]]
    assert not errors and not any("/api/resident/" in r for r in urls)
    p.context.close()
    # Reopen the same database. No world mutation or extra data in a receipt.
    api(f"/app/api/worlds/{key}/open", {})
    saved = api("/api/world")
    assert saved["digest"] == w["digest"], (seed, w["digest"], saved["digest"])
    assert api(ROUTE, {k:data[k] for k in ("world_id","ids","digest","now_minutes")}) == data
    print(json.dumps(stats,ensure_ascii=False,sort_keys=True),flush=True)
    return stats


def pause(env, shots):
    browser, base, api, home = env
    old = create(api, 150, 78301)
    key = old["world_id"]
    p, errors, urls = page(browser,base,768)
    save(p,"Улица")
    before,_,_ = opened(p,urls)
    seen=marks(p)
    assert not before["rows"]
    # Avoid transmitting unrelated live WS boot records for a very long turn.
    p.goto("about:blank")
    api("/api/run",{"days":270})
    api(f"/app/api/worlds/{key}/open",{})
    w=api("/api/world")
    p.goto(base+"/#/people")
    p.select_option("#pp-group","Улица")
    assert marks(p) == seen
    data,ms,calls = opened(p,urls)
    assert data["floor"] > before["head"]
    assert "Только последнее окно" in p.inner_text("#pf-cover") and marks(p)!=seen
    stats = measure(api,home,old,w,data)
    shot(p,shots,"after-pause")
    assert not errors and not any("/api/resident/" in x for x in urls)
    print("270 days after first open",ms,calls,json.dumps(stats,ensure_ascii=False,sort_keys=True),flush=True)
    p.context.close()


def baseline(env, shots):
    browser, base, api, _ = env
    create(api,32,78001)
    p, errors, urls = page(browser,base,1440)
    save(p,"Соседи")
    api("/api/run",{"days":28})
    p.reload()
    p.wait_for_selector("#pp-q")
    assert p.input_value("#pp-group") == "Соседи"
    assert p.locator("#pp-body time, #pp-follow").count() == 0
    assert not marks(p) and not errors and not any("/api/resident/" in x or x == ROUTE for x in urls)
    shot(p, shots, "before")
    print("№54, 28 days: saved group recovered, 0 dated items and 0 dossier queries")
    p.context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exe")
    parser.add_argument("series",choices=["baseline","pilot","main","owner","browser","pause"])
    parser.add_argument("--shots",type=Path)
    args=parser.parse_args()
    with desktop(args.exe) as env:
        if args.series == "baseline":
            baseline(env,args.shots)
        elif args.series == "pause":
            pause(env,args.shots)
        elif args.series == "browser":
            from journeys import verify
            verify(env,args.shots)
        else:
            sets = {"pilot":[(32,78001,28)], "owner":[(48,78201,42),(48,78202,42)],
                    "main":[(32,78101,60),(32,78102,60),(1000,78103,28)]}
            for case in sets[args.series]:
                audit(env,*case,args.shots)
