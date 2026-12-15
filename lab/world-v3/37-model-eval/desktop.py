"""Probe real desktop paths on a disposable synthetic world. No changes to the game."""
import argparse
import json
import sys
import tempfile
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from cases import corpus


def respond(handler):
    srv = handler.server
    payload = json.loads(handler.rfile.read(int(handler.headers["Content-Length"])))
    srv.requests.append(payload)
    result = srv.reply(payload)
    data = json.dumps(result, ensure_ascii=False).encode()
    handler.send_response(200)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


def response(payload, content, finish="stop"):
    if not isinstance(content, str):
        content = json.dumps(content, ensure_ascii=False)
    return {"model": payload["model"],
            "choices": [{"message": {"content": content}, "finish_reason": finish}]}


@contextmanager
def desktop(root, exe):
    sys.path.insert(0, str(Path(root).resolve() / "scripts"))
    import studio16_cases as helper
    if helper.ROOT != Path(root).resolve():
        raise RuntimeError("Запустите каждый desktop в отдельном процессе")
    orig = helper.Model.do_POST
    helper.Model.do_POST = respond
    try:
        with tempfile.TemporaryDirectory() as folder, helper.desktop(str(Path(exe).resolve()), folder) as app:
            app.setup()
            app.world(37001)
            app.token37 = app.models[helper.SECOND]
            app.model.requests = []
            yield app
            if app.api(app.prefix + "prepare", {"offline": True})["people"] != app.data["people"]:
                raise AssertionError("Самоприменение или изменение исходного состава")
    finally:
        helper.Model.do_POST = orig


def before(app, code, case):
    n = int(code[1:3])
    card = deepcopy(app.data["template"])
    card.update(id=1, real=False, name=case["name"], age=24+n, city="kyiv", district="podilskyi",
                profession="engineer", wage=9200+n, cash=6410+n, owns_home=False,
                sex="female" if n in (1, 3, 5, 7, 9, 11) else "male")
    card.pop("occupation", None)
    card["portrait"]["biography"] = f"{card['name']} работает в Киеве. Бережёт старый фотоальбом."
    card["portrait"]["daily_life"]["hobbies"] = ["фото"]
    card["portrait"]["goals"]["long_term"] = ["Собрать архив"]
    return card


def trial(app, code, case, reply, fill=False):
    app.model.requests = []
    app.model.reply = reply
    body = dict(message=case["message"], model_id=app.token37, revision=app.data["revision"])
    if case["task"] == "create":
        path = "create-character"
        body.update(id=app.data["next_id"], fill_missing=fill)
    else:
        path = "chat"
        body.update(person=before(app, code, case), scene={"locks": case["locks"]},
                    scope=case["scope"], history=[])
    url = app.base + "/app/api/" + app.prefix + path
    req = Request(url, data=json.dumps(body).encode(),
                  headers={"Content-Type": "application/json", "X-AIWorld": "1"})
    try:
        with urlopen(req, timeout=45) as fd:
            return fd.status, json.load(fd)
    except HTTPError as e:
        return e.code, json.loads(e.read())


def capture(app):
    data = {}
    for code, case in corpus().items():
        if case["task"] not in ("create", "edit"):
            continue
        empty = {"reply": "Уточните вводные?"}
        empty.update({"person": None} if case["task"] == "create" else {"changes": {}})
        status, answer = trial(app, code, case, lambda p: response(p, empty))
        if status != 200 or len(app.model.requests) != 1:
            raise RuntimeError((code, status, answer))
        payload, = app.model.requests
        if json.loads(payload["messages"][1]["content"])["message"] != case["message"]:
            raise AssertionError(code)
        data[code] = payload
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("game", type=Path)
    parser.add_argument("exe", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    with desktop(args.game, args.exe) as d:
        result = capture(d)
        args.destination.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        print(len(result), "перехваченных запросов без вызова модели")
