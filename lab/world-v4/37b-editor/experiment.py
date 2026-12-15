"""Local-only capture → generation → replay. All descriptions are fictional."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler

from cases import corpus

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import studio16_cases as tools

def dump(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)

def digest(x):
    return sha256(dump(x).encode()).hexdigest()

def serve(handler):
    model = handler.server
    payload = json.loads(handler.rfile.read(int(handler.headers["Content-Length"])))
    model.sent.append(payload)
    reply = model.reply(payload)
    result = {"model":payload["model"], "choices":[{
        "message":{"content":reply["text"]}, "finish_reason":reply["finish"]}]}
    data = dump(result).encode()
    handler.send_response(200)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)

@contextmanager
def studio(exe, folder=None):
    orig = tools.Model.do_POST
    tools.Model.do_POST = serve
    try:
        with TemporaryDirectory() as tmp, tools.desktop(str(Path(exe).resolve()), folder or tmp) as app:
            app.setup()
            app.world(37005)
            yield app
            assert app.api(app.prefix+"prepare", {"offline":True})["people"] == app.data["people"]
    finally:
        tools.Model.do_POST = orig

def source(app):
    card = deepcopy(app.data["template"])
    card.update(id=1, name="Таисия Север", age=30, city="kyiv", district="podilskyi",
                sex="female", real=False, profession="engineer", wage=10510, cash=4600)
    card.pop("occupation", None)
    card["portrait"]["biography"] = "Родилась в Полтаве. Играет в школьном оркестре по воскресеньям."
    card["portrait"]["appearance"]["height_cm"] = 167
    return card

def request(app, case, mode):
    args = dict(message=case["message"], revision=app.data["revision"], model_id=app.models[tools.SECOND])
    if mode in ("C", "L"):
        args["verified_draft"] = True
    if case["scope"]:
        args.update(person=source(app), scene={"locks":["portrait.biography"]}, scope=case["scope"], history=[])
        return app.prefix+"chat",args
    args.update(id=app.data["next_id"],fill_missing=False)
    return app.prefix+"create-character",args

class StopRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def send(app, path, args, answer):
    app.model.sent = []
    app.model.reply = answer
    req = Request(app.base+"/app/api/"+path, data=dump(args).encode(),
                  headers={"Content-Type":"application/json","X-AIWorld":"1"})
    # Only the local test harness waits on the desktop process here.
    # Neither the model collection limit (240 s) nor R6 timeouts change.
    try:
        with build_opener(ProxyHandler({}), StopRedirect()).open(req, timeout=60) as r:
            return r.status, json.load(r)
    except HTTPError as exc:
        return exc.code, json.loads(exc.read())

def response(x):
    return dict(finish="stop",text=dump(x))

def payload_for(app, key, arm):
    case = corpus()[key]
    path, args = request(app,case,arm)
    sample = {"reply":"Уточните?"}
    sample.update({"changes":{}} if case["scope"] else {"person":None})
    status, result = send(app,path,args,lambda _: response(sample))
    if not app.model.sent:
        return None
    assert len(app.model.sent)==1 and status==200, (key,status,result)
    raw = deepcopy(app.model.sent[0])
    if arm == "B":
        # Ablation, not a user-facing mode. Keep all fields and replace
        # examples with type labels; only identifiers in the menus.
        ctx = json.loads(raw["messages"][1]["content"])
        if case["scope"]:
            ctx["person"] = {"name":args["person"]["name"], "current":read(args["person"],case["scope"])}
        else:
            def typed(v):
                if isinstance(v, dict):
                    return {k:typed(x) for k,x in v.items()}
                if isinstance(v, list):
                    return ["строка"]
                return {type(None):"id или null",str:"строка",int:"число",float:"число",bool:"boolean"}[type(v)]
            ctx["sample"] = typed(ctx["sample"])
            ctx["jobs"] = list(ctx["jobs"])
        ctx["fields"] = [x[0] for x in ctx["fields"]]
        raw["messages"][1]["content"] = dump(ctx)
    raw.update(model="studio-q3",seed=370500+list(corpus()).index(key),
               max_tokens=((400 if arm=="L" else 240) if case["scope"] else (3000 if arm=="L" else 1800)))
    return raw

def read(card, path):
    for k in path.split("."):
        if not isinstance(card,dict) or k not in card:
            return None
        card=card[k]
    return card

def jobs(app, phase):
    if phase == "control":
        keys=[k for k in corpus() if k.startswith(("D","P"))]
        pairs=[(k,a) for i,k in enumerate(keys) for a in ("AB" if i%2==0 else "BA")]
    elif phase == "prototype":
        keys=[k for k in corpus() if k.startswith(("D","P"))]
        pairs=[(k,a) for i,k in enumerate(keys) for a in ("CL" if i%2==0 else "LC")]
    else:
        pairs=[(k,"C") for k in corpus() if k.startswith(("C","E","X"))]
    return [(k,a,payload_for(app,k,a)) for k,a in pairs]

def run(job, port=37381):
    key,arm,body=job
    row=dict(id=key,arm=arm,input_hash=digest(body))
    if body is None:
        return dict(row,local_rule=True)
    url=f"http://127.0.0.1:{port}/v1/chat/completions"
    req=Request(url,data=dump(body).encode(),headers={"Content-Type":"application/json"})
    t=perf_counter()
    try:
        with build_opener(ProxyHandler({}),StopRedirect()).open(req, timeout=240) as fp:
            reply=json.loads(fp.read(2_000_000))
        if reply.get("model")!=body["model"]:
            raise RuntimeError("Подменён ID модели")
        choice=reply["choices"][0]
        row.update(finish=choice["finish_reason"],text=choice["message"]["content"],
                   tokens=[reply["usage"]["prompt_tokens"],reply["usage"]["completion_tokens"]])
    except HTTPError as exc:
        row["error"]=f"HTTP {exc.code}"
    except (OSError,ValueError,IndexError,KeyError,RuntimeError) as exc:
        row["error"]=type(exc).__name__
    return dict(row,ms=round((perf_counter()-t)*1000))

def collect(exe, phase, destination):
    with studio(exe) as app:
        batch=jobs(app,phase)
    manifest=dict(cases=digest(corpus()), requests=[[k,a,digest(body)] for k,a,body in batch])
    destination.with_suffix(".manifest").write_text(dump(manifest)+"\n",encoding="utf8")
    with destination.open("x",encoding="utf8") as out, ThreadPoolExecutor(2) as pool:
        for row in pool.map(run,batch):
            print(dump(row),file=out,flush=True)
            print(row["id"],row["arm"],row.get("error") or row.get("finish","rule"),
                  row.get("tokens"),row.get("ms"),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("exe",type=Path)
    p.add_argument("phase",choices=["control","prototype","test"])
    p.add_argument("destination",type=Path)
    args=p.parse_args()
    collect(args.exe,args.phase,args.destination)
