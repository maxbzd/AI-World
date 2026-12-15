"""Manual import into a *new* R6 copy only; never accepts a destination id."""
from __future__ import annotations

from copy import deepcopy
import re
from dossier import digest, leaves
from studio import post


def url(port):
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Нужен номер локального порта R6")
    return f"http://127.0.0.1:{port}"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def listing(port):
    base = url(port)
    state = post(base,"/app/api/state",None)
    require(state["app"]=="aiworld" and state["mode"]=="mock" and not state["check_updates"],
            "В R6 нужен режим без моделей (mock) и отключённые обновления")
    require(not state.get("world") and not (state.get("job") and not state["job"].get("finished")),
            "Закройте текущий мир и дождитесь окончания задач")
    return post(base,"/app/api/worlds",None)["worlds"]


def linked(port, source, copy, opened):
    data = post(url(port),"/app/api/worlds",None)
    rows = [w for w in data["worlds"] if w["id"] == copy]
    require(len(rows)==1 and rows[0]["parent"]==source and source!=copy,
            "Родитель копии не подтверждён. Остановка.")
    require(data["current"]==(copy if opened else None), "Открыт другой мир. Остановка.")


def bind(card, metadata):
    require("id" not in card and card.get("real") is False, "Ожидалась новая вымышленная карточка без ID")
    person = deepcopy(card)
    person["id"] = metadata["next_id"]
    require(type(person["id"]) is int and 0 < person["id"] < 10_000_000, "Недопустимый ID")
    require(person["district"] in metadata["cities"].get(person["city"],[]), "География этого мира отличается")
    field = person.get("occupation",{}).get("field")
    require(not person["profession"] or field in {x[0] for x in metadata["fields"]},
            "Направление не входит в справочник этого мира")
    require(person.get("profession") not in metadata["jobs"], "Используйте свободное название профессии")
    def shape(p):
        # R6 uses a map, not a fixed language roster. Some worlds have "en", others do not.
        return set(leaves(dict(p,languages={}))) - {"occupation.field","occupation.schedule"}
    require(shape(person)==shape(metadata["template"]), "Структура карточки R6 изменилась")
    require(isinstance(person.get("languages"),dict) and bool(person["languages"]) and
            all(re.fullmatch("[a-z]{2}",k) and type(v) in (int,float) and 0 <= v <= 1
                for k,v in person["languages"].items()),"Проверьте языки")
    require(len(metadata["people"]) < metadata["max_people"], "В копии нет места для нового жителя")
    require(all(p["id"]!=person["id"] for p in metadata["people"]), "ID занят")
    return person


def import_copy(port, source, card, admit, confirm, show=print):
    base = url(port)
    source_pattern = r"[A-Za-z0-9_-]{1,100}"
    require(re.fullmatch(source_pattern, source), "Проверьте идентификатор исходного мира")
    pool = {w["id"]:w for w in listing(port)}
    require(source in pool, "Исходный мир не найден")
    fingerprint = digest(card)
    mode = "добавление к действующему составу" if admit else "подготовка и старт копии из Студии"
    show(f"Источник: {pool[source]['name']} ({source}); {mode}. Исходник не открываю.")
    if not confirm("Создать и открыть копию? Её нужно будет убрать вручную даже при отмене.", "КОПИЯ"):
        return {"status":"cancelled"}
    fresh = {w["id"]:w for w in listing(port)}
    require(fresh.get(source)==pool[source] and digest(card)==fingerprint,"Источник или карточка изменились")
    pool = fresh
    target = post(base, f"/app/api/worlds/{source}/duplicate",
                  {"name": "Проба 45 · " + card["name"], "reseed":False}, timeout=120)["id"]
    require(re.fullmatch(source_pattern,target) and target not in pool, "Нет нового идентификатора копии")
    show(f"Новая копия {target}. При остановке не повторяйте команду вслепую: сначала проверьте копию.")
    linked(port, source, target, False)
    post(base, f"/app/api/worlds/{target}/open", {})
    linked(port, source, target, True)
    prefix = f"/app/api/studio/{target}/"
    for _ in range(12):
        data = post(base, prefix+"prepare", {"offline":True,"admit":admit}, timeout=90)
        if not data.get("remaining"):
            break
    require(not data.get("remaining") and data.get("admit") is admit,
            "Подготовка не завершилась или неверно выбран режим Студии")
    person = bind(card,data)
    roster = [*data["people"], person]
    request = dict(people=roster, revision=data["revision"])
    if not admit:
        check = post(base, prefix+"preview", dict(request,scenario={},generated=[person["id"]]),timeout=90)
        require(check["ok"] is True,"R6 отклонила предпросмотр")
        show("R6 проверила полный профиль и состав. Старт зафиксирует весь состав этой копии.")
    else:
        show("В действующем мире R6 проверит состав во время записи, отдельного preview у admit нет.")
    show(f"+ {person['name']} · ID {person['id']}; новых жителей: 1. Фото, связи, предприятия не добавляются.")
    token = digest([target,person,data["revision"]])[:8]
    if not confirm("Проверили содержание, возраст, быт и ограничения? Записать в эту копию?", token):
        return {"status":"copy_only", "copy":target}
    linked(port, source, target, True)
    require(fingerprint == digest(card) and person == bind(card,data), "Карточка изменилась")
    receipt = post(base, prefix+"start", dict(request,photos={},admit=admit), timeout=120)
    require(receipt["ok"] is True,"Нет подтверждения R6, не повторяйте запись")
    linked(port,source,target,True)
    saved = post(base,f"/api/resident/{person['id']}",None)
    require(saved["name"]==person["name"] and saved["age"]==person["age"] and
            saved["portrait"]["biography"]==person["portrait"]["biography"],
            "Запись подтверждена, но чтение отличается. Проверьте эту копию вручную.")
    return {"status":"saved", "copy":target, "resident":person["id"]}
