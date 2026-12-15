"""Desktop journeys. Real R6 worlds first; deliberately altered snapshots last."""
import argparse
from pathlib import Path

from bench import QUERY, ROLE, shot, settle
from desktop import desktop, viewer, world


def ids(p):
    return p.locator("[data-pp-id]").evaluate_all("els => els.map(e => Number(e.dataset.ppId))")


def active_id(p):
    return p.evaluate("""() => {
        const active = document.activeElement;
        if (!active.matches('tr.clickable,button[data-card]')) return -1;
        return Number((active.closest('[data-pp-id]') || active.querySelector('[data-pp-id]'))?.dataset.ppId);
    }""")


def save(p, name):
    p.press("#pp-save", "Enter")
    p.fill("#pp-label", name)
    p.press("#pp-label", "Enter")
    assert p.input_value("#pp-group") == name and not p.is_visible(".people-dialog")


def select_by_key(p, control, value):
    index = p.eval_on_selector(control, "(e,v)=>[...e.options].findIndex(o=>o.value===v)", value)
    assert index >= 0
    p.focus(control)
    p.keyboard.press("Home")
    native_menu = p.eval_on_selector(control, "e=>getComputedStyle(e).appearance==='base-select'")
    if native_menu:
        p.keyboard.press("ArrowDown")
    for _ in range(index):
        p.keyboard.press("ArrowDown")
    if native_menu:
        p.keyboard.press("Enter")
    assert p.input_value(control) == value, (control, p.input_value(control), value, native_menu)


def open_focused(p, expected):
    assert active_id(p) == expected, active_id(p)
    p.keyboard.press("Enter")
    p.wait_for_selector(".drawer.open #dr-body [data-tab=observe]")
    assert p.url.endswith(f"?r={expected}"), p.url


def back(p, expected):
    p.keyboard.press("Escape")
    p.wait_for_selector(".drawer.open", state="hidden")
    settle(p)
    assert active_id(p) == expected, p.evaluate("document.activeElement.outerHTML.slice(0,100)")


def next_day(p):
    with p.expect_response("**/api/world") as response:
        p.keyboard.press("Alt+1")
    assert response.value.ok
    settle(p)


def keyboard(browser, base, width, shots):
    p, errors, dossiers = viewer(browser, base, width, height=844 if width == 390 else 900)
    select_by_key(p, "#pp-city", "kyiv")
    select_by_key(p, "#pp-age", "25-39")
    p.focus("#pp-q")
    p.keyboard.insert_text(QUERY)
    settle(p)
    assert ids(p) == [137]
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert p.eval_on_selector("#pp-body", "e=>e.clientHeight>170")
    shot(p, shots, f"keyboard-{width}")
    p.keyboard.press("Enter")
    open_focused(p, 137)
    back(p, 137)
    assert len(dossiers) == 1
    save(p, "Трамваи")
    assert ids(p) == [137]
    p.press("#play-reset", "Enter")
    p.fill("#pp-q", "Зарічна")
    assert sorted(ids(p)) == [137, 138, 139]
    for person in (137, 139):
        p.press(f'[data-pp-pin="{person}"]', "Space")
    assert len(dossiers) == 1, dossiers
    save(p, "Две Марты")
    assert sorted(ids(p)) == [137, 139]
    for _ in range(2):
        if _:
            reload(p)
            assert sorted(ids(p)) == [137, 139]
        p.press("#pp-random", "Enter")
        assert "Капитал и популярность не влияют" in p.inner_text("#pp-result")
        if _ == 0:
            first = p.inner_text("#pp-visit")
        else:
            assert first != p.inner_text("#pp-visit")
    settle(p)
    if width == 1440:
        shot(p, shots, "draw")
    assert len(dossiers) == 1
    p.press("#pp-delete", "Enter")
    p.keyboard.press("Escape")
    assert p.input_value("#pp-group") == "Две Марты"
    p.press("#pp-delete", "Enter")
    p.press("#pp-ok", "Enter")
    assert p.locator("#pp-group option").count() == 2
    select_by_key(p, "#pp-group", "Трамваи")
    p.fill("#pp-q", "q-no-such-person")
    assert p.is_disabled("#pp-save") and p.is_visible("#pp-reset")
    p.press("#pp-reset", "Enter")
    assert p.input_value("#pp-group") == p.input_value("#pp-city") == p.input_value("#pp-q") == ""
    assert p.evaluate("document.activeElement.id") == "pp-q"
    assert not errors and len(dossiers) == 1, (errors, dossiers)
    p.close()
    print("Desktop keyboard", width, "OK; 1 intentional dossier request")


def travel(p, cards, turn):
    p.press('[data-v="cards"]' if cards else '[data-v="table"]', "Enter")
    settle(p)
    port = ".cards-scroll" if cards else "#pp-tbl"
    if cards:
        assert len(ids(p)) == 60
        p.press("#pp-more", "Enter")
        assert len(ids(p)) == 120
        elem = p.locator("[data-card]").nth(74)
        elem.evaluate("e=>e.scrollIntoView({block:'center'})")
        person = int(elem.get_attribute("data-card"))
    else:
        assert len(ids(p)) < 40, "not virtualized"
        p.eval_on_selector(port, "e=>e.scrollTop=3800")
        p.wait_for_selector('#pp-tbl tr[data-i="72"]')
        elem = p.locator('#pp-tbl tr[data-i="72"]')
        person = int(elem.locator("[data-pp-id]").get_attribute("data-pp-id"))
    elem.focus()
    settle(p)
    top = elem.bounding_box()["y"]
    open_focused(p, person)
    if turn:
        next_day(p)
    back(p, person)
    new_top = p.evaluate("document.activeElement.getBoundingClientRect().top")
    assert abs(new_top - top) < 2, (person, new_top, top)
    print("return", "cards" if cards else "table", person, "turn", turn, "offset", new_top - top)


def reload(p):
    p.reload()
    p.wait_for_selector("#pp-q")
    settle(p)


def worlds(browser, base, call, key, shots):
    p, errors, dossiers = viewer(browser, base, 1440)
    p.fill("#pp-q", QUERY)
    save(p, "Трое")
    p.select_option("#pp-city", "kyiv")
    p.select_option("#pp-kind", "part_time")
    p.select_option("#pp-age", "25-39")
    p.fill("#pp-q", "Марта")
    assert ids(p) == [137]
    next_day(p)
    reload(p)
    for k, v in dict(city="kyiv", age="25-39", q="Марта", group="Трое", kind="part_time").items():
        assert p.input_value("#pp-" + k) == v, k
    assert ids(p) == [137]
    assert not dossiers, dossiers
    shot(p, shots, "after-day")
    twin = call(f"/app/api/worlds/{key}/duplicate", {"name": "Копия", "reseed": False})["id"]
    assert twin != key
    call(f"/app/api/worlds/{twin}/open", {})
    reload(p)
    assert not p.input_value("#pp-group") and p.locator("#pp-group option").count() == 1
    p.fill("#pp-q", "№138")
    save(p, "Трое")
    assert ids(p) == [138]
    call(f"/app/api/worlds/{key}/open", {})
    reload(p)
    p.select_option("#pp-group", "Трое")
    assert sorted(ids(p)) == [137, 138, 139]
    assert not dossiers
    print("Desktop reloaded +1 day, duplicate world with same IDs, no background dossiers OK")
    p.press("#play-reset", "Enter")
    for cards in (False, True):
        travel(p, cards, False)
        travel(p, cards, True)
    assert not errors, errors
    p.close()


def subscription(browser, base, call):
    p, errors, dossiers = viewer(browser, base, 1440)
    before = [x["id"] for x in call("/api/world")["residents"] if x["observed"]]
    assert 137 not in before
    p.fill("#pp-q", "№137")
    save(p, "Личная подборка")
    assert not dossiers
    p.press("#pp-q", "Enter")
    open_focused(p, 137)
    p.press("[data-tab=observe]", "Enter")
    with p.expect_response("**/api/world"):
        p.press("[data-act=watch]", "Enter")
    back(p, 137)
    p.press("#play-reset", "Enter")
    p.press("#pp-quick [data-status=watch]", "Enter")
    assert sorted(ids(p)) == sorted(before + [137])
    p.press("#pp-q", "Enter")
    open_focused(p, 137)
    p.press("[data-tab=observe]", "Enter")
    with p.expect_response("**/api/world"):
        p.press("[data-act=watch]", "Enter")
    p.keyboard.press("Escape")
    p.wait_for_selector(".drawer.open", state="hidden")
    assert sorted(ids(p)) == sorted(before)
    assert p.locator("#pp-group option").count() == 2
    assert not errors, errors
    p.close()
    print("Desktop real subscribe/unsubscribe independent of selections OK")

def snapshot(p, edit):
    p.evaluate("""async code => {
      const {R} = await import('/app/core/store.js');
      const w = structuredClone(R.world.value);
      const person = w.residents.find(r => r.id === 137);
      const change = %s;
      change(w,person);
      w._by = new Map(w.residents.map(r=>[r.id,r]));
      R.world.set(w);
    }""" % ("(w,r)=>{"+edit+"}"))
    settle(p)


def fixtures(browser, base):
    p, errors, dossiers = viewer(browser, base, 1440)
    p.fill("#pp-q", QUERY)
    assert sorted(ids(p)) == [137, 138, 139]
    save(p, "Три <угла>")
    p.select_option("#pp-prof", ROLE)
    snapshot(p, "r.profession = 'Смотритель <маяка>'; r.alive = false;")
    assert sorted(ids(p)) == [138, 139]
    p.select_option("#pp-prof", "Смотритель <маяка>")
    p.select_option("#pp-status", "dead")
    assert ids(p) == [137] and "Смотритель <маяка>" in p.inner_text("#pp-body")
    p.press("#pp-random", "Enter")
    assert "нет живых" in p.inner_text("#pp-result")
    snapshot(p, "w.residents = w.residents.filter(x=>x.id !== r.id);")
    assert not ids(p) and "отсутствуют: 1" in p.inner_text("#pp-note")
    assert "больше нет" in p.inner_text("#pp-prof")
    p.press("#play-reset", "Enter")
    snapshot(p, "w.world_id = null")
    assert p.is_disabled("#pp-save") and "Нет ID" in p.inner_text("#pp-note")
    assert p.locator("#pp-group option").count() == 1
    snapshot(p, "w.world_id='other'; w.residents=[]")
    assert not ids(p) and p.is_disabled("#pp-save")
    assert not errors and not dossiers, (errors, dossiers)
    p.close()
    print("Fixture profession, death, missing person, missing world ID, empty world OK")


def keyboard_scroll(browser, base):
    p, errors, dossiers = viewer(browser, base, 1440)
    p.press("#pp-q", "Enter")
    for i in range(18):
        for pin in (False, True):
            settle(p)
            current = p.evaluate("""() => {
              const a = document.activeElement;
              return [Number(a.closest('tr')?.dataset.i), a.matches('[data-pp-pin]')];
            }""")
            assert current == [i, pin], (i, pin, current)
            p.keyboard.press("Tab")
    assert not errors and not dossiers
    p.close()
    print("Desktop Tab crosses virtual window through row 18 and checkbox OK")


def restore_jump(browser, base):
    p, errors, dossiers = viewer(browser, base, 1440)
    p.eval_on_selector("#pp-tbl", "e=>e.scrollTop=3800")
    p.wait_for_selector('#pp-tbl tr[data-i="72"]')
    elem = p.locator('#pp-tbl tr[data-i="72"]')
    elem.focus()
    person = int(elem.locator("[data-pp-id]").get_attribute("data-pp-id"))
    top = elem.bounding_box()["y"]
    open_focused(p, person)
    # Controlled reorder during an open dossier: rank 73 -> 121; no change to Sim.
    snapshot(p, f"w.residents.forEach((x,i)=>x.net_worth_uah=1000-i);"
                f"w.residents.find(x=>x.id==={person}).net_worth_uah = 879.5;")
    back(p, person)
    settle(p)
    offset = p.evaluate("document.activeElement.getBoundingClientRect().top") - top
    assert active_id(p) == person and abs(offset) < 2, (active_id(p), person, offset)
    assert len(dossiers) == 1 and not errors, (dossiers, errors)
    p.close()
    print("Fixture long-distance rank jump while dossier open OK")


def pressure(browser, base, key):
    p, errors, dossiers = viewer(browser, base, 1440)
    p.fill("#pp-q", "№138")
    # Another save's city link spreads the legacy filter object.
    p.evaluate("""() => {
        const f=JSON.parse(localStorage.getItem('aiw.peopleFilters'));
        localStorage.setItem('aiw.peopleFilters',JSON.stringify({
          ...f,owner:'different',city:'kyiv',q:'',prof:'',age:'',status:'all',view:'cards'}));
    }""")
    reload(p)
    assert p.input_value("#pp-city") == "kyiv", "cross-world navigation lost city"
    p.press("#play-reset", "Enter")
    p.fill("#pp-q", "№137")
    p.evaluate("""() => {
      const save = Storage.prototype.setItem;
      Storage.prototype.setItem = function(k,v) {
        if (k.startsWith('aiw.people.v1:')) throw Error('Denied');
        return save.call(this,k,v);
      };
    }""")
    p.press("#pp-save", "Enter")
    p.fill("#pp-label", "Тест")
    p.press("#pp-label", "Enter")
    assert p.is_visible(".people-dialog") and "Не удалось записать" in p.inner_text("#pp-error")
    p.keyboard.press("Escape")
    p.evaluate("k => localStorage['aiw.people.v1:' + k] = '{bad'", key)
    reload(p)
    assert "Не удалось прочесть" in p.inner_text("#pp-note") and p.is_disabled("#pp-save")
    assert not errors and not dossiers, (errors, dossiers)
    p.close()
    print("Fixture legacy city link, quota failure, corrupted storage OK")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("exe")
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    with desktop(args.exe) as (browser, base, call):
        w = world(call, 150, custom=True)
        print("Chromium", browser.version)
        for width in [390, 768, 1440]:
            keyboard(browser, base, width, args.shots)
        worlds(browser, base, call, w["world_id"], args.shots)
        subscription(browser, base, call)
        fixtures(browser, base)
        keyboard_scroll(browser, base)
        restore_jump(browser, base)
        pressure(browser, base, w["world_id"])


if __name__ == "__main__":
    main()
