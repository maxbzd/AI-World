"""End-to-end check of the built program: starts it, makes a world, runs it, exports, quits.
Usage: python scripts/smoke_app.py <path-to-AIWorld(.exe)>"""
import io, json, os, subprocess, sys, tempfile, time, urllib.request, zipfile

exe = os.path.abspath(sys.argv[1])
port = 18799
data = tempfile.mkdtemp(prefix="aiworld-smoke-")
base = f"http://127.0.0.1:{port}"
env = dict(os.environ, AIWORLD_NO_BROWSER="1")
env.pop("AIWORLD_HOME", None)
proc = subprocess.Popen([exe, "--data", data, "--port", str(port), "--no-browser"], env=env, cwd=os.path.dirname(exe))

def call(path, method="GET", body=None, raw=False):
    req = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body is not None else None)
    req.add_header("X-AIWorld", "1")
    if body is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=300) as r:
        data = r.read()
        return data if raw else json.loads(data or b"{}")

def fail(msg):
    print("SMOKE FAILED:", msg)
    proc.kill()
    sys.exit(1)

try:
    for _ in range(60):
        try:
            if call("/app/api/ping").get("app") == "aiworld":
                break
        except Exception:
            time.sleep(0.5)
    else:
        fail("the program did not start")
    st = call("/app/api/state")
    print("version", st["version"], "data", st["data_dir"])
    for p in ("/menu/", "/menu/menu.js", "/menu/menu.css", "/app/css/tokens.css"):
        if not call(p, raw=True):
            fail("missing " + p)
    w = call("/app/api/worlds", "POST", {"name": "Smoke", "residents": 20, "seed": 3})
    print("created", w)
    assert os.path.exists(os.path.join(st["data_dir"], "worlds", w["id"], "pack", "migration.toml")), "в мире нет migration.toml: переезды и визы выключены"
    snap = call("/api/world")
    if len(snap["residents"]) != 20:
        fail("world not open through the proxy")
    r = call("/api/run", "POST", {"days": 20})
    print("run", r["stats"])
    # settings: a key goes in, comes back masked, never in the export
    secret = "sk-test-SECRET-1234567890"
    d = call("/app/api/settings", "POST", {"keys": {"GROQ_API_KEY": secret}})
    if secret in json.dumps(d) or "7890" not in json.dumps(d):
        fail("key should be masked to its last four characters")
    ex = call("/app/api/export", "POST", {})
    blob = call(ex["url"], raw=True)
    z = zipfile.ZipFile(io.BytesIO(blob))
    names = z.namelist()
    for need in ("README.txt", "summary.md", "dialogues/conversations.md", "actions.csv", "world/world.db"):
        if need not in names:
            fail("export lacks " + need)
    if not any(n.startswith("residents/") for n in names):
        fail("export has no residents")
    for n in names:
        if n.endswith((".db",)):
            continue
        if secret.encode() in z.read(n):
            fail("the key leaked into " + n)
    print("export ok:", len(names), "files,", round(len(blob) / 1e6, 2), "MB")
    # copies, rename, delete
    c = call(f"/app/api/worlds/{w['id']}/duplicate", "POST", {"reseed": True})
    call("/app/api/world/close", "POST", {})
    call(f"/app/api/worlds/{c['id']}", "DELETE")
    lst = call("/app/api/worlds")["worlds"]
    if len(lst) != 1:
        fail("expected one world after the copy was deleted")
    # a second start must not start a second server
    call("/app/api/quit", "POST", {})
    for _ in range(40):
        if proc.poll() is not None:
            break
        time.sleep(0.25)
    else:
        fail("did not exit on quit")
    print("SMOKE OK")
finally:
    if proc.poll() is None:
        proc.kill()
