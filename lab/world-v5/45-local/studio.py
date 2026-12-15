"""R6 itself, not a re-implementation of its admission checks. Local lab only."""
from __future__ import annotations
from contextlib import contextmanager
import sys
import re
from pathlib import Path
from tempfile import TemporaryDirectory
import json
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.error import HTTPError
from http.server import BaseHTTPRequestHandler
from copy import deepcopy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def post(base, path, obj, timeout=30, auth=None):
    if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}",base) or not 1<=int(base.rsplit(":",1)[1])<=65535:
        raise ValueError("Нужен локальный порт")
    headers={"Content-Type":"application/json","X-AIWorld":"1"}
    if auth:
        headers["Authorization"]="Bearer "+auth
    req = Request(base + path, data=compact(obj).encode() if obj is not None else None,
                  headers=headers)
    with build_opener(ProxyHandler({}), NoRedirect()).open(req,timeout=timeout) as res:
        return json.loads(res.read(4_000_000))


def capture(handler: BaseHTTPRequestHandler):
    data = json.loads(handler.rfile.read(int(handler.headers["Content-Length"])))
    handler.server.sent.append(data)
    content, finish = handler.server.output
    payload = compact({"model": data["model"],"choices":[{"message":{"content":content},
                                                           "finish_reason":finish}]}).encode()
    handler.send_response(200)
    handler.send_header("Content-Type","application/json")
    handler.send_header("Content-Length",str(len(payload)))
    handler.end_headers()
    handler.wfile.write(payload)


@contextmanager
def studio(exe):
    """Temporary world + local replay only, no data from other worlds."""
    sys.path.insert(0,str(ROOT / "scripts"))
    import studio16_cases as tools
    old = tools.Model.do_POST
    tools.Model.do_POST = capture
    try:
        with TemporaryDirectory() as folder, tools.desktop(str(Path(exe).resolve()), folder) as app:
            app.setup()
            app.world(45009)
            app.choice = app.models[tools.SECOND]
            yield app
            if app.api(app.prefix+"prepare",{"offline":True})["people"] != app.data["people"]:
                raise RuntimeError("Предпросмотр изменил мир")
    finally:
        tools.Model.do_POST = old
        sys.path.pop(0)


def replay(app, prompt, text='{"reply":"Нужно уточнение","person":null}', finish="stop"):
    req = dict(message=prompt, revision=app.data["revision"], id=app.data["next_id"],
               model_id=app.choice, fill_missing=False)
    app.model.sent.clear()
    app.model.output = text, finish
    try:
        response = post(app.base, "/app/api/"+app.prefix+"create-character", req)
        code = 200
    except HTTPError as e:
        response = {"error":e.read().decode()[:300]}
        code = e.code
    if len(app.model.sent) != 1:
        raise ValueError(f"Ожидался один запрос: {code}, {response}")
    return deepcopy(app.model.sent[0]), code, response
