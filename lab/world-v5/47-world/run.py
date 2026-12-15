"""Launch the local, offline God Mode lab. No inputs from the game's saves."""
import argparse
import json
import secrets
import threading
import tomllib
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from experiment import (Cancelled, DB, LAB, MODE, archived, build, experiment,
                        load_run, trace)


class Lab:
    def __init__(self, binary, root):
        self.binary, self.root = binary, root
        self.lock = threading.Lock()
        self.status = dict(busy=False, step="", id=None, error=None)
        self.cancel = threading.Event()

    def update(self, **fields):
        with self.lock:
            self.status.update(fields)

    def launch(self, cfg):
        with self.lock:
            if self.status["busy"]:
                raise ValueError("Дождитесь завершения расчёта")
            self.cancel = threading.Event()
            self.status = dict(busy=True, step="Подготовка…", id=None, error=None)
        threading.Thread(target=self.calculate, args=(cfg,), daemon=False).start()

    def calculate(self, cfg):
        try:
            result = experiment(self.binary, self.root, cfg, cancel=self.cancel,
                                notify=lambda msg: self.update(step=msg))
            self.update(busy=False, step="Готово", id=result["id"])
        except Cancelled:
            self.update(busy=False, step="Отменено. Предыдущие развилки сохранены.")
        except Exception as exc:
            self.update(busy=False, step="Расчёт остановлен", error=str(exc))


def listen(lab, port=0):
    entry = "/" + secrets.token_urlsafe(20) + "/"
    with (LAB.parents[2]/"data"/"world"/"migration.toml").open("rb") as f:
        pack = tomllib.load(f)
    routes = list(dict.fromkeys((r["from"],r["to"]) for r in pack["route"]))

    class Page(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def send(self, data, kind="application/json", status=200):
            if not isinstance(data, bytes):
                data = json.dumps(data, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", kind+"; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; frame-ancestors 'none'; object-src 'none'")
            self.end_headers()
            self.wfile.write(data)

        def route(self, post=False):
            url = urlsplit(self.path)
            if (self.headers.get("Host") != host or not url.path.startswith(entry)
                    or (post and (self.headers.get("Origin") != "http://"+host
                                  or self.headers.get("Content-Type") != "application/json"))):
                return self.send({}, status=403)
            route = url.path[len(entry):]
            try:
                if post:
                    n = int(self.headers.get("Content-Length", -1))
                    if not 0 <= n <= 8192:
                        raise ValueError("Слишком большой запрос")
                    payload = json.loads(self.rfile.read(n))
                    if route == "run":
                        lab.launch(payload)
                        return self.send({"started":True})
                    if route == "cancel":
                        lab.cancel.set()
                        return self.send({"requested":True})
                    return self.send({}, status=404)
                if route in ("", "lab.js", "style.css"):
                    kind = {"":"text/html", "lab.js":"text/javascript", "style.css":"text/css"}[route]
                    return self.send((LAB/(route or "index.html")).read_bytes(), kind)
                if route == "routes":
                    return self.send(routes)
                if route == "state":
                    with lab.lock:
                        state = dict(lab.status)
                    state["archive"] = archived(lab.root)
                    return self.send(state)
                if route in ("view","events"):
                    args = parse_qs(url.query)
                    name = args["id"][0]
                    out = load_run(lab.root, name)
                    if route == "view":
                        return self.send(out)
                    person = int(args["who"][0])
                    pos = int(args["sample"][0])
                    if pos not in range(4) or str(person) not in out["seed"]["people"]:
                        raise ValueError("Неизвестная дата или житель")
                    return self.send({k: trace(lab.root/name/k/DB, out["seed"]["seq"],
                                               out[k]["samples"][pos]["seq"], person)
                                      for k in ("a","b")})
                return self.send({}, status=404)
            except (KeyError, ValueError, OSError, IndexError, RecursionError) as exc:
                return self.send({"error":str(exc)}, status=400)

        def do_GET(self):
            self.route()

        def do_POST(self):
            self.route(True)

    server = ThreadingHTTPServer(("127.0.0.1",port), Page)
    host = "127.0.0.1:"+str(server.server_port)
    return server, "http://"+host+entry


def main():
    cli = argparse.ArgumentParser(description="AI World • Развилка времени")
    cli.add_argument("--archive", type=Path, default=LAB.parents[1]/"run"/"world47")
    cli.add_argument("--demo", action="store_true", help="Проверить обе истории с перезапуском")
    cli.add_argument("--no-browser", action="store_true")
    args = cli.parse_args()
    lab = Lab(build(), args.archive.resolve())
    if args.demo:
        out = experiment(lab.binary, lab.root, MODE, repeat=True, notify=print)
        print(lab.root / out["id"])
        for k in ("a","b"):
            sample = out[k]["samples"][-1]
            print(k.upper(), sample["state"], sample["stats"])
        return
    server, url = listen(lab)
    print("Откройте", url, "\nАрхив:", lab.root, flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        lab.cancel.set()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
