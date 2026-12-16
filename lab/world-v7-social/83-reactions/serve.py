"""Read-only localhost fixture; not a multiuser authority or game server."""
import argparse
import json
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
VIEWER = HERE.parents[2] / "viewer" / "app"


def make_server(binary, port=0):
    data = json.loads(subprocess.check_output([str(binary)]))
    files = {
        "/": (HERE / "index.html", "text/html"),
        "/discussion83.js": (VIEWER / "ui/discussion83.js", "text/javascript"),
        "/discussion83.css": (VIEWER / "css/discussion83.css", "text/css"),
    }

    def page(q):
        post, tab, after = q["post_id"][0], q["tab"][0], int(q["after"][0])
        route = data["routes"][post]
        pages = route["pages"]
        if tab == "comments":
            cursor = 0
            for item in pages:
                if cursor == after:
                    reply = dict(item)
                    break
                cursor = item["next"]
            else:
                return None
        else:
            if after:
                return None
            reply = {**pages[0], **route["tabs"][tab], "comments": []}
        if post == "104":
            links = [a for a in data["private"] if a["target_id"] == 104]
            sender = next(a["actor"]["display_name"] for a in links if a["kind"] == "share")
            saved = any(a["kind"] == "save" for a in links)
            reply["context"] = f"Личное · {sender} переслал ссылку Нике" + (" · Сохранено" if saved else "")
        elif post == "105":
            reply["context"] = "Сервер «Квартет» / Комната «Репетиции» · Доступ Ники"
        reply["revision"] = 1  # immutable demo snapshot
        return reply

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            if url.path in files:
                path, mime = files[url.path]
                raw = path.read_bytes()
            elif url.path == "/page":
                try:
                    record = page(parse_qs(url.query))
                except (KeyError, ValueError, IndexError):
                    record = None
                if record is None:
                    return self.send_error(404)
                raw = json.dumps(record, ensure_ascii=False).encode()
                mime = "application/json"
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--port", type=int, default=8383)
    args = parser.parse_args()
    with make_server(args.binary.resolve(), args.port) as server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()
