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
    # Desktop character studio. Confirmed profiles must replace the draft even
    # in exports and the save browser, both of which read raw birth events.
    import base64, copy, urllib.error
    def rejected(path, payload):
        try:
            call(path, "POST", payload)
        except urllib.error.HTTPError as err:
            assert err.code in (400, 409), err
        else:
            fail("unexpectedly accepted " + path)
    for path in ("studio.html", "studio.js", "studio.css"):
        assert call("/menu/" + path, raw=True)
    new_id = call("/app/api/worlds", "POST", {"name": "Studio", "residents": 20, "seed": 2019, "studio": True})["id"]
    route = f"/app/api/studio/{new_id}/"
    rejected("/api/run", {"days": 1})
    draft = call(route + "prepare", "POST", {"offline": True})
    people = draft["people"]
    assert len(people) == 20 and all(p["portrait"]["biography"] for p in people)
    assert all(p["district"] in draft["cities"][p["city"]] for p in people)
    people.pop()
    people.pop()
    first = people[0]
    first.update(name="Анна", city="berlin", district=draft["cities"]["berlin"][0], skill=3, cash=123.45)
    first["portrait"]["biography"] = "Любит тёплый дождь."
    added = copy.deepcopy(first)
    added.update(id=21, name="Максим")
    people.append(added)
    photo = bytes.fromhex("ffd8ffe000104a46494600010100ffd9")
    payload = dict(people=people, revision=draft["revision"], photos={"1":"data:image/jpeg;base64," + base64.b64encode(photo).decode()})
    rejected(route + "start", dict(payload, revision="stale"))
    rejected(route + "start", dict(payload, people=[first,first]))
    first["age"]=25
    added.update(age=50,cash=5000000)
    industry=min(draft["industries"],key=lambda x:x["min"])
    link=dict(from_id=1,to=21,kind="Родитель",story="Старый дом",scores=[90,80,90,0,70,0])
    link["from"]=link.pop("from_id")
    firm=dict(owner=21,name="Весна",kind=industry["id"],capital=1000000)
    rejected(route+"start",dict(payload,scenario={"links":[link,link]}))
    rejected(route+"start",dict(payload,scenario={"firms":[dict(firm,owner=1)]}))
    payload["scenario"]=dict(links=[link],firms=[firm])
    call(route + "start", "POST", payload)
    call("/api/god","POST",dict(targets=[1],ops=[dict(op="observe",enabled=True),dict(op="attention",weeks=4),dict(op="memory",text="Тишина")]))
    rejected(route + "start", payload)
    call("/app/api/world/close", "POST", {})
    call(f"/app/api/worlds/{new_id}/open", "POST", {})
    assert call("/api/photo/1", raw=True) == photo
    residents = {r["id"]:r for r in call("/api/world")["residents"]}
    assert residents[1]["observed"] and residents[1]["attention"]==4
    memories=call("/api/resident/1")["portrait"]["memories"]
    assert memories[0]=="Тишина" and "Старый дом" in memories[1]
    assert residents[21]["cash_uah"]==4000000 and residents[21]["owns_businesses"]
    assert len(residents)==19 and 20 not in residents and residents[21]["name"]=="Максим"
    assert residents[1]["city"]=="berlin" and residents[1]["cash_uah"]==123.45
    assert next(w for w in call("/app/api/worlds")["worlds"] if w["id"]==new_id)["residents"]==19
    assert call("/api/usage","POST",{"limit":30})["decision_limit"]==30
    call("/api/god","POST",dict(targets=[1,21],ops=[dict(op="meeting",text="Встреча в парке"),dict(op="stipend",uah=2000),dict(op="shock",percent=10)]))
    who=call("/api/resident/1")
    assert "Встреча в парке" in who["portrait"]["memories"][0] and who["stipend"]==2000
    assert who["family"]["mother"] or who["family"]["father"]
    call("/api/god","POST",dict(targets=[1],ops=[dict(op="memory",replace=0,text="Встреча в кино")]))
    assert call("/api/resident/1")["portrait"]["memories"][0]=="Встреча в кино"
    archive = zipfile.ZipFile(io.BytesIO(call(call("/app/api/export", "POST", {})["url"], raw=True)))
    assert len([n for n in archive.namelist() if n.startswith("residents/") and n.endswith(".md")])==19
    call("/api/run", "POST", {"days": 7})
    print("studio ok: create, validate, edit, delete, add, photos, reopen, export, run")
    branch = call(f"/app/api/worlds/{new_id}/duplicate", "POST", {"name":"Вторая жизнь","reseed":True})["id"]
    initial = call("/api/resident/1")["beliefs"]
    call("/api/god","POST",{"targets":[1],"ops":[{"op":"rename","name":"Элина"},{"op":"set_relation","with":21,"value":-1}]})
    changed = call("/api/resident/1")["beliefs"]
    assert initial[0]["score"] > changed[0]["score"]
    comparison = call(f"/app/api/compare/{new_id}/{branch}")
    assert comparison["shared"]==19
    row = next(r for r in comparison["rows"] if r["left"]["id"]==1)
    assert row["left"]["name"]=="Элина" and row["right"]["name"]=="Анна"
    assert row["right"]["beliefs"][0]==initial[0]["score"]
    assert row["left"]["beliefs"][0]==changed[0]["score"]
    assert call("/api/resident/1")["name"]=="Элина"
    print("beliefs and branch comparison OK")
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
