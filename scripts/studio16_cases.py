"""Paired transport/validation trials, never a score for a live model or ASR.

python scripts/studio16_cases.py target/release/AIWorld --baseline /tmp/base/AIWorld --split dev
Requires Python 3.10+, Playwright (shared smoke fixture), no provider account.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from collections import Counter, defaultdict
from contextlib import contextmanager
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from smoke_studio_next import ROOT, fixture, port

sys.path.insert(0, str(ROOT))
from lab.cast_quality.cards import put
from lab.cast_quality.corpus import cases
from lab.cast_quality.fixtures import example

FIRST, SECOND = "studio-first", "studio-second"
VOICE_KEY = "only-a-synthetic-voice-key"


def proposal(ctx, case):
    """A deterministic, deliberately *artificial* answer, not generated prose."""
    response = fixture(dict(ctx, message="full fixture"), "ПОЛНАЯ")
    person = response["person"]
    if case:
        person.pop("occupation")
        person.update(profession=None, wage=0)
        for path, value in example(case, shape="changes")["changes"].items():
            put(person, path, value)
        person["portrait"]["headline"] += " · заметки района"
        person["portrait"]["appearance"]["style"] += " и сумка на плече"
        # The legacy cast_quality keys do not constitute a Studio Next dossier.
        # Supply fixed additional details for all arms, never in the application.
        person["portrait"]["biography"] += (
            " По вечерам записывает истории соседей, считает расходы и аккуратно "
            "подписывает даты на обороте старых снимков района."
        )
    return response


class Model(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        model = self.server
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path.endswith("/images/generations"):
            self.server.sent.append((payload["model"], {"image": True}))
            result = json.dumps({"data": [{"b64_json": "synthetic-image"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(result)))
            self.end_headers()
            self.wfile.write(result)
            return
        system, raw = [m["content"] for m in payload["messages"]]
        ctx = json.loads(raw)
        model.sent.append((payload["model"], ctx))
        kind = model.kind
        if kind == "limited":
            self.send_error(429, "fixture")
            return
        if "missing" in ctx:
            assert ctx["missing"] == ["portrait.history.childhood"]
            assert "childhood" not in ctx["partial"]["portrait"]["history"]
            response = {"fill": {ctx["missing"][0]: model.childhood}}
            if kind == "overwrite":
                response["fill"]["age"] = 103
        elif "sample" in ctx:
            assert "ПОЛНАЯ" in system
            response = proposal(ctx, model.case)
            p = response["person"]
            if kind == "two":
                response["person"] = {k: p[k] for k in ("name", "age")}
            elif kind in {"missing", "overwrite"}:
                model.childhood = p["portrait"]["history"].pop("childhood")
            elif kind == "question":
                response = {"reply": "Уточните итоговую сумму в гривнах.", "person": None}
            elif kind == "malformed":
                response = '{"reply":"bad","person":null,"person":{}}'
            elif kind == "late":
                time.sleep(.6)
            elif kind == "extra":
                p.update(model.extra)
                portrait = p["portrait"]
                portrait["biography"] = portrait["biography"].replace("Марта Зарічна", p["name"])
                if "2017" in ctx["message"]:
                    portrait["history"]["turning_points"] = ["В 2017 году переехала из Праги в Киев"]
                if "утраты" in ctx["message"]:
                    portrait["biography"] += " После утраты ценит возможность побыть одной."
        elif kind == "edit":
            data = example(model.case, shape="changes")
            response = {"reply": data["reply"], "changes": data["changes"]}
        elif kind == "forged":
            response = {"reply": "Подмена", "changes": model.extra}
        else:
            if kind == "late":
                time.sleep(.7)
            response = fixture(ctx, system)
        content = response if isinstance(response, str) else json.dumps(response)
        actual = "unrequested-model" if kind == "substitution" else payload["model"]
        if kind == "suffix":
            actual = "paid-" + payload["model"]
        finish = "length" if kind == "truncated" else "stop"
        result = json.dumps({"model": actual, "choices": [{"message": {"content": content},
                                                            "finish_reason": finish}]}).encode()
        if kind == "failed_json":
            result = json.dumps({"error": {"code": "json_validate_failed",
                                           "failed_generation": content}}).encode()
        self.send_response(400 if kind == "failed_json" else 200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(result)))
        self.end_headers()
        self.wfile.write(result)


class Desktop:
    def __init__(self, address, model):
        self.base, self.model = address, model

    def api(self, path, body=None, status=200, headers=None):
        req = Request(self.base + "/app/api/" + path,
                      data=body if isinstance(body, bytes) or body is None else json.dumps(body).encode(),
                      headers={"X-AIWorld": "1", "Content-Type": "application/json", **(headers or {})})
        try:
            with urlopen(req, timeout=30) as r:
                code, data = r.status, r.read().decode()
        except HTTPError as e:
            code, data = e.code, e.read().decode()
        assert code == status, (path, code, status, data[:320])
        return json.loads(data) if code == 200 else data

    def setup(self):
        address = f"http://127.0.0.1:{self.model.server_port}/v1"
        self.api("settings", dict(
            mode="models", parallel=0, check_updates=False,
            custom=[dict(name=m, model=m, base_url=address, rpm=6000) for m in [FIRST, SECOND]],
            keys={"CUSTOM_STUDIO_FIRST_API_KEY": "local-synthetic-key-one",
                  "CUSTOM_STUDIO_SECOND_API_KEY": "local-synthetic-key-two"},
            enabled=[FIRST, SECOND],
        ))

    def world(self, seed):
        self.world_id = self.api("worlds", dict(name=f"Студия {seed}", seed=seed,
                                                residents=5, studio=True))["id"]
        self.prefix = f"studio/{self.world_id}/"
        self.data = self.api(self.prefix + "prepare", dict(offline=True))
        self.models = {m["name"]: m["id"] for m in self.data.get("editors", [])}
        self.ui = self.base + "/menu/studio.html?id=" + self.world_id
        return self.data


@contextmanager
def desktop(exe, folder, custom_env=None):
    model = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    model.sent, model.kind, model.case = [], "full", None
    Thread(target=model.serve_forever, daemon=True).start()
    settings = Path(folder) / "settings.json"
    if not settings.exists():
        settings.write_text('{"check_updates":false,"mode":"mock"}')
    bind = port()
    client = Desktop(f"http://127.0.0.1:{bind}", model)
    env = dict(os.environ, AIWORLD_HOME=str(ROOT), AIWORLD_NO_BROWSER="1",
               HTTPS_PROXY="http://127.0.0.1:1", https_proxy="http://127.0.0.1:1",
               NO_PROXY="127.0.0.1,localhost", no_proxy="127.0.0.1,localhost")
    env.update(custom_env or {})
    proc = subprocess.Popen([exe, "--no-browser", "--data", str(folder), "--port", str(bind)], env=env)
    try:
        for _ in range(150):
            try:
                if client.api("ping")["pid"] == proc.pid:
                    break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError("Desktop API did not start")
        yield client
    finally:
        proc.terminate()
        proc.wait(timeout=20)
        model.shutdown()
        model.server_close()


TRIALS = ("full", "two", "missing", "question", "malformed", "overwrite")


def creation(app, case, arm, kind):
    model, world = app.model, app.data
    model.kind, model.case = kind, case
    req = dict(message=case.message, id=world["next_id"], revision=world["revision"])
    if arm != "A":
        req.update(model_id=app.models[SECOND], fill_missing=arm == "C")
    expected = kind == "full" or (kind == "missing" and arm == "C")
    success = expected or kind == "question"
    repaired = arm == "C" and kind in {"missing", "overwrite"}
    code = 200 if success else 502 if kind == "malformed" or repaired else 422
    before = len(model.sent)
    data = app.api(app.prefix + "create-character", req, code)
    sent = model.sent[before:]
    assert all(name == (FIRST if arm == "A" else SECOND) for name, _ in sent)
    assert all(ctx["message"] == case.message for _, ctx in sent)
    assert len(sent) == (3 if kind == "malformed" and arm == "A" else 1 + int(repaired))
    if arm != "A":
        if success:
            assert data["calls"] == len(sent)
        else:
            assert f"обращений: {len(sent)}" in data, data
    if expected:
        assert data["person"]["age"] == case.labels["equal"]["age"]
        assert data["person"]["name"] == case.labels["equal"]["name"]
        assert data["person"]["id"] == world["next_id"]
        if repaired:
            assert data["person"]["portrait"]["history"]["childhood"] == model.childhood
    if kind == "question":
        assert data["person"] is None
    return Counter(trials=1, calls=len(sent), complete=int(expected), questions=int(kind == "question"),
                   refusals=int(not success))


def edit(app, case, arm):
    model, world = app.model, app.data
    person = deepcopy(case.before)
    person["id"] = 1
    model.case, model.kind = case, "edit"
    req = dict(person=person, history=[], scene=dict(locks=sorted(case.locked)), message=case.message)
    if arm != "A":
        req.update(model_id=app.models[SECOND], revision=world["revision"])
    n = len(model.sent)
    data = app.api(app.prefix + "chat", req)
    assert data["changes"] == case.labels.get("equal", {}), (case.id, data)
    assert len(model.sent) == n + 1 and model.sent[-1][0] == (FIRST if arm == "A" else SECOND)
    model.kind, model.extra = "forged", {"real": True}
    app.api(app.prefix + "chat", req, 422)
    req["scene"]["locks"].append("name")
    model.extra = {"name": "Подмена"}
    app.api(app.prefix + "chat", req, 422)
    return Counter(edits=1, protections=2)


def trials(exe, arms, split):
    grouped = defaultdict(list)
    for case in cases(split).values():
        grouped[case.family].append(case)
    with TemporaryDirectory() as folder, desktop(exe, folder) as app:
        app.setup()
        metrics = {arm: [] for arm in arms}
        for family, rows in grouped.items():
            initial = app.world(16000 + int(family[1:]))
            for arm in arms:
                total = Counter()
                for case in rows:
                    if case.mode == "create":
                        for kind in TRIALS:
                            total.update(creation(app, case, arm, kind))
                    else:
                        total.update(edit(app, case, arm))
                metrics[arm].append(total)
                assert app.api(app.prefix + "prepare", dict(offline=True))["people"] == initial["people"]
                print(split, family, arm, dict(total))
        for arm, rows in metrics.items():
            print("TOTAL", split, arm, len(rows), "worlds", dict(sum(rows, Counter())))


def movements(exe, original):
    """Separate post-review holdout; no mining random successes in the old smoke."""
    totals = Counter()
    with TemporaryDirectory() as folder, desktop(exe, folder) as app:
        app.setup()
        for i in range(12):
            w = app.world(16301 + i)
            cities = w["cities"]
            # Hold out the exact reproducer Amsterdam -> Bangkok, center.
            overlaps = [(a, b, d) for a, b in combinations(sorted(cities), 2)
                        for d in sorted(set(cities[a]) & set(cities[b]))
                        if (a, b) != ("amsterdam", "bangkok")]
            old, new, district = overlaps[(i * 79) % len(overlaps)]
            other = next(d for d in cities[old] if d != district)
            outsider = next(c for c in sorted(cities) if district not in cities[c])
            person = dict(w["people"][0], city=old, district=district)
            app.model.kind = "forged"
            for label, change, locks, expected in [
                ("same", {"city": old}, [], 200 if original else 422),
                ("alias", {"city": new}, [], 200 if original else 422),
                ("unrelated", {"city": outsider}, [], 422),
                ("pair", {"city": new, "district": district}, [], 200),
                ("district", {"district": other}, [], 200),
                ("locked", {"city": new, "district": district}, ["district"], 422),
            ]:
                app.model.extra = change
                req = dict(person=person, message="Смена района", scene={"locks": locks}, history=[])
                if not original:
                    req.update(model_id=app.models[SECOND], revision=w["revision"])
                out = app.api(app.prefix + "chat", req, expected)
                if expected == 200:
                    assert out["changes"] == change
                totals[(label, expected)] += 1
            assert app.api(app.prefix + "prepare", {"offline": True})["people"] == w["people"]
    print("Moves", "base" if original else "candidate", "12 worlds", dict(totals))


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("exe")
    args.add_argument("--baseline")
    args.add_argument("--split", choices=("dev", "control", "moves"), required=True)
    opts = args.parse_args()
    if opts.split == "moves":
        if opts.baseline:
            movements(opts.baseline, True)
        movements(opts.exe, False)
        sys.exit(0)
    if opts.baseline:
        trials(opts.baseline, ["A"], opts.split)
    else:
        print("Original binary not supplied: A skipped")
    trials(opts.exe, ["B", "C"], opts.split)
