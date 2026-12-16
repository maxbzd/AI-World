"""Keyboard and churn in disposable R6. Synthetic transport faults are marked."""
import json
from urllib.error import HTTPError

from check import ROUTE, SECRET, create, marks, measure, opened, page, save, settle, shot


def change(api, who, *ops):
    api("/api/god", dict(targets=[who], ops=ops, note=SECRET))


def job(role):
    return dict(op="set_job", profession=role, wage_uah=32761)


def leave(p):
    p.keyboard.press("Escape")
    p.wait_for_selector(".pf-dialog", state="hidden")
    settle(p)
    assert p.evaluate("document.activeElement.id") == "pp-follow"


def refresh(p, api):
    digest = api("/api/world")["digest"]
    p.wait_for_function("d=>window.__aiw.R.world.value.digest===d", arg=digest)
    settle(p)


def pick(p, n):
    p.fill("#pp-q", f"№{n}")
    p.press(f'[data-pp-pin="{n}"]', "Space")


def run_width(env, w, width, shots):
    browser, base, api, home = env
    p, errors, urls = page(browser, base, width)
    p.fill("#pp-q", "№1")
    assert not marks(p)
    p.press("#pp-q", "Enter")
    is_card = p.evaluate("document.activeElement.matches('[data-card]')")
    p.keyboard.press("Shift+Tab" if is_card else "Tab")
    assert p.evaluate("document.activeElement.dataset.ppPin") == "1"
    p.keyboard.press("Space")
    pick(p, 2)
    pick(p, 3)
    save(p,"Наш двор")
    assert p.input_value("#pp-group") == "Наш двор"
    assert not marks(p) and ROUTE not in urls
    data, ms, calls = opened(p,urls)
    assert data["ids"] == [1,2,3] and len(marks(p)) == 1
    now = api("/api/world")
    stats = measure(api, home, w, now, data)
    assert stats["captured"] >= 6
    assert "Только тёзка" not in p.inner_text(".pf-dialog")
    assert p.locator('[data-pf-person="3"]').count() > 0
    assert not p.locator('[data-pf-person="4"]').count()
    assert not p.locator(".pf-dialog img").count()
    assert not any("/api/resident/" in x for x in urls)
    assert len(data["rows"]) == p.locator("#pf-stream article").count()
    assert len(data["rows"]) == p.locator("#pf-stream time").count()
    assert len(data["rows"]) == p.locator("#pf-stream summary").count()
    assert not p.evaluate("document.documentElement.scrollWidth>innerWidth")
    shot(p,shots,f"people-{width}")
    p.press('[data-pf-topic="Работа"]',"Enter")
    assert p.locator("[data-pf-seq]:not([data-kind=job])").count() == 0
    p.press('[data-pf-topic=""]',"Enter")
    row = p.locator('[data-kind="move"]').last
    row.locator("summary").press("Enter")
    assert row.locator("details").evaluate("d=>d.open")
    button = row.locator("[data-pf-person]").first
    button.focus()
    settle(p)
    bookmark = marks(p)
    top = p.eval_on_selector("#pf-stream", "n=>n.scrollTop")
    shot(p,shots,f"proof-{width}")
    button.press("Enter")
    p.wait_for_selector(".drawer.open #dr-body [data-tab=observe]")
    assert len([x for x in urls if "/api/resident/" in x]) == 1
    p.keyboard.press("Escape")
    p.wait_for_selector(".pf-dialog[open]")
    settle(p)
    assert row.locator("details").evaluate("n=>n.open")
    assert button.evaluate("n=>document.activeElement===n")
    assert abs(p.eval_on_selector("#pf-stream", "n=>n.scrollTop")-top)<2
    assert marks(p) == bookmark and urls.count(ROUTE) == 1
    leave(p)
    opened(p, urls)
    assert "нет новых" in p.inner_text("#pf-stream")
    assert not p.locator("[data-pf-seq]").count()
    p.press("#pf-history","Enter")
    assert p.locator("[data-pf-seq]").count() == len(data["rows"])
    leave(p)
    p.press("#pp-delete","Enter")
    p.press("#pp-ok","Enter")
    assert not marks(p) and not p.input_value("#pp-group")
    assert not errors, errors
    p.context.close()
    print(width,"keyboard, projection, links, dossier, back, repeat and removal:",ms,"ms",calls,flush=True)


def churn(env, key, shots):
    browser, base, api, _ = env
    p, errors, urls = page(browser,base,1440)
    # A one-person search is independent of the group with the same member.
    p.fill("#pp-q","№1")
    direct, _, _ = opened(p,urls)
    assert direct["ids"] == [1]
    assert all(1 in r["people"] for r in direct["rows"])
    leave(p)
    save(p,"Свой")
    first, _, _ = opened(p,urls)
    assert first == direct and len(marks(p)) == 2
    p.locator("article summary").first.press("Enter")
    before = p.inner_text("#pf-stream")
    seen = marks(p)
    change(api,1,job("Реставратор мозаик"))
    refresh(p,api)
    assert p.is_visible("#pf-refresh")
    assert before == p.inner_text("#pf-stream") and seen == marks(p)
    assert urls.count(ROUTE) == 2
    shot(p,shots,"during-change")
    opened(p,urls,"#pf-refresh")
    assert p.locator("article").count() == 1 and "Реставратор мозаик" in p.inner_text("#pf-stream")
    assert marks(p) != seen
    seen = marks(p)
    # A turn while the person drawer is open must not discard its parent.
    p.locator(".pf-person").first.press("Enter")
    p.wait_for_selector(".drawer.open #dr-body [data-tab=observe]")
    change(api,1,job("Осветитель"))
    refresh(p,api)
    p.keyboard.press("Escape")
    p.wait_for_selector(".pf-dialog[open] #pf-refresh")
    assert "Реставратор мозаик" in p.inner_text("#pf-stream") and seen == marks(p)
    assert p.evaluate("document.activeElement.dataset.pfPerson") == "1"
    opened(p,urls,"#pf-refresh")
    assert "Осветитель" in p.inner_text("#pf-stream")
    other = p.context.new_page()
    other.goto(base+"/#/people")
    other.select_option("#pp-group","Свой")
    other.press("#pp-delete","Enter")
    other.press("#pp-ok","Enter")
    p.wait_for_selector(".pf-dialog",state="hidden")
    assert not p.input_value("#pp-group") and len(marks(p)) == 1
    other.close()
    p.bring_to_front()
    p.fill("#pp-q","№2")
    save(p,"Свой")
    same_seed = api(f"/app/api/worlds/{key}/duplicate",dict(name="Соседи",reseed=False))["id"]
    assert same_seed != key
    stale = api("/api/world")
    api(f"/app/api/worlds/{same_seed}/open",{})
    for badids, wrongworld, code in (([1],key,409),([0],same_seed,400),
                                      ([1,1],same_seed,400),([987654],same_seed,409)):
        try:
            api(ROUTE,dict(ids=badids,world_id=wrongworld,digest=stale["digest"],now_minutes=stale["now_minutes"]))
            raise AssertionError("accepted invalid selection")
        except HTTPError as e:
            assert e.code == code
    p.reload()
    p.wait_for_selector("#pp-q")
    assert p.locator("#pp-group option").count() == 1
    p.fill("#pp-q","№1")
    save(p,"Свой")
    twin, _, _ = opened(p,urls)
    assert twin["world_id"] == same_seed and len(marks(p)) == 2
    assert twin["digest"] == stale["digest"] and twin["now_minutes"] == stale["now_minutes"]
    assert p.locator("article").count() >= 2
    api(f"/app/api/worlds/{key}/open",{})
    p.evaluate("window.__aiw.R.world.load().then(()=>true)")
    p.wait_for_selector(".pf-dialog",state="hidden")
    assert not p.input_value("#pp-group")
    p.select_option("#pp-group","Свой")
    assert not errors, errors
    p.context.close()
    print("active update, tab deletion, twin save, exact world and selector checks OK",flush=True)


def faults(env, shots):
    # Explicit controlled API substitutions. No claim that these are live events.
    browser, base, api, _ = env
    p, errors, urls = page(browser,base,768)
    p.fill("#pp-q","№1")
    w = api("/api/world")
    q = dict(ids=[1],world_id=w["world_id"],digest=w["digest"],now_minutes=w["now_minutes"])
    real = api(ROUTE,q)
    assert real["rows"]
    for patch in ({"world_id":"other"}, {"ids":[4]}, {"digest":"old"},
                  {"rows":[dict(real["rows"][0], people=[4])]},
                  {"rows":[dict(real["rows"][0], source="reflected")]},
                  {"rows":[dict(real["rows"][0], fact=dict(kind="memory",text=SECRET))]}):
        p.route("**"+ROUTE,lambda r: r.fulfill(json={**real,**patch}),times=1)
        p.press("#pp-follow","Enter")
        p.wait_for_selector("#pf-refresh")
        assert not marks(p) and not p.locator("article").count()
        assert SECRET not in p.inner_text(".pf-dialog")
        leave(p)
    # Hold a genuine response until after cancellation.
    held = []
    p.route("**"+ROUTE,lambda r: held.append(r),times=1)
    with p.expect_request("**"+ROUTE):
        p.press("#pp-follow","Enter")
    leave(p)
    assert held
    held[0].fulfill(json=real)
    settle(p)
    assert not marks(p)
    gap = dict(real,scanned=real["scanned"]-1,missing=1)
    p.route("**"+ROUTE,lambda r: r.fulfill(json=gap),times=1)
    opened(p,urls)
    warning = p.inner_text("#pf-cover")
    assert "Разрыв" in warning and "общих черновиков" in warning and not marks(p)
    assert "не изменена" in p.inner_text("#pf-notice")
    shot(p,shots,"fixture-gap")
    leave(p)
    opened(p,urls)
    assert len(marks(p)) == 1 and p.locator("[data-pf-seq]").count() == len(real["rows"])
    leave(p)
    # Real server refuses a deliberately stale revision. Refresh must reload
    # the snapshot before retrying the exact selection, never advance on 409.
    seen = marks(p)
    p.fill("#pp-q","№2")
    p.route("**"+ROUTE,lambda r: r.continue_(post_data=json.dumps({**q,"ids":[2],"digest":"old"})),times=1)
    with p.expect_response("**"+ROUTE) as rejected:
        p.press("#pp-follow","Enter")
    assert rejected.value.status == 409
    p.wait_for_selector("#pf-refresh")
    assert marks(p) == seen
    _, _, calls = opened(p,urls,"#pf-refresh")
    assert len(marks(p)) == 2 and "/api/world" in calls
    leave(p)
    # Simulate denied local storage, without altering any real user settings.
    p.evaluate("""()=>{
      const set=Storage.prototype.setItem;
      Storage.prototype.setItem=function(k,v){
        if(k.startsWith('aiw.follow.v1:'))throw Error('denied');
        return set.call(this,k,v);
      };
    }""")
    p.fill("#pp-q","№3")
    opened(p,urls)
    assert "сохранить" in p.inner_text("#pf-notice") and len(marks(p)) == 2
    assert not errors, errors
    left=marks(p)
    leave(p)
    p.goto(base+"/#/people?follow=off")
    p.reload()
    p.wait_for_selector("#pp-q")
    assert marks(p) == left and not p.locator("#pp-follow").count()
    p.context.close()
    print("fixtures: stale world/IDs/revision, private record, late response, gap, denial and off OK",flush=True)


def change_while_loading(env):
    browser, base, api, _ = env
    p, errors, urls = page(browser,base,768)
    p.fill("#pp-q","№2")
    original = api("/api/world")
    other = api("/app/api/worlds/" + original["world_id"] + "/duplicate",
                dict(name="Вторая версия",reseed=False))["id"]
    held = []
    p.route("**"+ROUTE,lambda r: held.append(r),times=1)
    with p.expect_request("**"+ROUTE) as request:
        p.press("#pp-follow","Enter")
    in_flight = api(ROUTE,request.value.post_data_json)
    assert in_flight["world_id"] == original["world_id"] and in_flight["rows"]
    assert held and not marks(p)
    api(f"/app/api/worlds/{other}/open",{})
    assert p.evaluate("window.__aiw.R.world.load().then(w=>w.world_id)") == other
    p.wait_for_selector(".pf-dialog",state="hidden")
    held[0].fulfill(json=in_flight)
    settle(p)
    assert not marks(p) and not p.locator(".pf-dialog article").count()
    p.fill("#pp-q","№2")
    new, _, _ = opened(p,urls)
    assert new["world_id"] == other and new["digest"] == original["digest"]
    assert len(marks(p)) == 1 and not errors
    p.context.close()
    print("controlled delay: previous world's response arrives after opening its genuine duplicate OK",flush=True)


def verify(env, shots):
    _, _, api, home = env
    w = create(api,32,78001)
    key = w["world_id"]
    for person in (1,4):
        change(api,person,dict(op="rename",name="Мария Орлова"))
    change(api,4,job("Только тёзка"))
    change(api,2,dict(op="rename",name="Олег Рыбак"),job("Инженер по звуку"),
           dict(op="memory",text=SECRET))
    change(api,1,dict(op="move_city",city="berlin",district="mitte"))
    change(api,1,dict(op="move_city",city="kyiv",district="obolonskyi"))
    change(api,1,job("Портной"))
    change(api,1,job("Архитектор"))
    change(api,3,dict(op="kill"))
    now=api("/api/world")
    assert not next(r for r in now["residents"] if r["id"] == 3)["alive"]
    assert next(r for r in now["residents"] if r["id"] == 1)["city"] == "kyiv"
    for width in (390,768,1440):
        run_width(env,w,width,shots)
    churn(env,key,shots)
    faults(env,shots)
    change_while_loading(env)
