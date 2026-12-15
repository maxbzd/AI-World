"""Local production HTTP and WS protocol probes, no browser or paid providers."""
from contextlib import contextmanager, nullcontext
import http.client
import json
import os
import re
import selectors
import subprocess as sp
import time

from build import ROOT


@contextmanager
def server(executable, db):
    env = {k: v for k, v in os.environ.items() if not k.startswith("AIWORLD_")}
    env.update(AIWORLD_MIND="mock", AIWORLD_PARALLEL="0", TOKIO_WORKER_THREADS="1", RUST_LOG="error")
    with sp.Popen([executable, "--db", db, "--port", "0"], cwd=ROOT, env=env,
                  stdout=sp.PIPE, text=True) as child:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(child.stdout, selectors.EVENT_READ)
                if not selector.select(30):
                    raise TimeoutError("no server port")
            url = child.stdout.readline().strip()
            match = re.fullmatch(r"aiworld-server: http://127\.0\.0\.1:(\d+)/", url)
            if not match:
                raise RuntimeError("unexpected server startup: " + url)
            yield int(match[1])
        finally:
            child.terminate()
            try:
                child.wait(5)
            except sp.TimeoutExpired:
                child.kill()
                child.wait()


def request(port, path, payload=None):
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
    try:
        start = time.perf_counter_ns()
        if payload:
            client.request("POST", path, json.dumps(payload), {"Content-Type": "application/json"})
        else:
            client.request("GET", path)
        resp = client.getresponse()
        raw = resp.read()
        us = (time.perf_counter_ns() - start) // 1000
        if resp.status != 200:
            raise RuntimeError(f"{path}: HTTP {resp.status}")
        return {"us": us, "bytes": len(raw)}, json.loads(raw)
    finally:
        client.close()


def measure(executable, db, state):
    with server(executable, db) as port:
        # Force the server to finish its own replay; startup isn't HTTP latency.
        request(port, "/api/events?after=0&limit=1")
        rows = []
        for _ in range(4):
            world, snapshot = request(port, "/api/world")
            dossier, person = request(port, "/api/resident/1")
            if snapshot["digest"] != state["world"] or person["id"] != 1 or not person["biography"]:
                raise ValueError("API returned the wrong world or dossier")
            rows.append({"world": world, "dossier": dossier})
        return rows


def observe(executable, db, connected):
    from websockets.sync.client import connect

    with server(executable, db) as port:
        request(port, "/api/world")
        watcher = connect(f"ws://127.0.0.1:{port}/ws", proxy=None, max_size=8 << 20) if connected else nullcontext()
        with watcher as socket:
            if connected:
                hello = json.loads(socket.recv(timeout=15))
                if hello["type"] != "hello":
                    raise ValueError("no WS handshake")
                seq = hello["last_seq"]
            latency, outcome = request(port, "/api/run", {"days": 7})
            _, snapshot = request(port, "/api/world")
            streamed = 0
            if connected:
                order = []
                while True:
                    message = json.loads(socket.recv(timeout=15))
                    kind = message["type"]
                    if kind == "events":
                        if order != ["run_started"]:
                            raise ValueError("out-of-order WS event batch")
                        for event in message["events"]:
                            seq += 1
                            streamed += 1
                            if event["seq"] != seq:
                                raise ValueError("missing or reordered WS event")
                        if message["last_seq"] != seq:
                            raise ValueError("bad batch watermark")
                    else:
                        order.append(kind)
                        if kind == "state" and message["world"] != snapshot:
                            raise ValueError("WS vs API mismatch")
                        if kind == "run_finished":
                            if outcome["stats"] != message["stats"]:
                                raise ValueError("WS stats mismatch")
                            break
                        if kind not in ("run_started", "state"):
                            raise ValueError(f"unexpected WS message: {kind}")
                if order != ["run_started", "state", "run_finished"] or not streamed:
                    raise ValueError(f"incomplete WS stream: {order}")
            return {"digest": snapshot["digest"], "stats": outcome["stats"], "streamed": streamed,
                    "run_us": latency["us"]}
