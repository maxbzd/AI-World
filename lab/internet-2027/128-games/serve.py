"""Local owner harness for viewer/games128.html. Uses the actual CLI and a
single explicitly selected R6 copy. No model calls or external requests."""
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess as sp
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT=Path(__file__).resolve().parents[3]
BIN=Path(os.environ.get("CARGO_TARGET_DIR",ROOT/"target")).resolve()/"debug"/"aiworld-games"

def cli(db,author,actor,work=1,request=None):
    cmd=[BIN,"--db",str(Path(db).resolve()),"--author",str(author),"--work",str(work)]
    if actor is not None:
        cmd.extend(["--actor",str(actor)])
    data=None
    if request is not None:
        cmd.append("--apply")
        data=json.dumps(request).encode()
    run=sp.run(cmd,input=data,cwd=ROOT,capture_output=True,timeout=45,check=True)
    return json.loads(run.stdout)

def server(db,author,actor=None,work=1):
    token=secrets.token_urlsafe(32)
    class Page(BaseHTTPRequestHandler):
        def log_message(self,*a): pass
        def send(self,code,data=b"",mime="application/json",*,key=False):
            self.send_response(code)
            self.send_header("Content-Type",mime+"; charset=utf-8")
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            if key:self.send_header("X-Local-Form",token)
            self.end_headers()
            self.wfile.write(data)
        def valid(self):
            return self.headers.get("Host")==f"127.0.0.1:{self.server.server_port}"
        def game(self,request=None):
            try:
                result=cli(db,author,actor,work,request)
            except (sp.SubprocessError,OSError,ValueError):
                return self.send(409)
            return self.send(200,json.dumps(result,ensure_ascii=False).encode(),key=actor is not None)
        def do_GET(self):
            if not self.valid():return self.send(403)
            if self.path=="/game":return self.game()
            if self.path in ("/","/games128.js"):
                name,mime=("games128.html","text/html") if self.path=="/" else ("games128.js","text/javascript")
                return self.send(200,(ROOT/"viewer"/name).read_bytes(),mime)
            self.send(404)
        def do_POST(self):
            if (not self.valid() or self.path!="/game" or actor is None
                or self.headers.get("Origin")!=f"http://127.0.0.1:{self.server.server_port}"
                or self.headers.get("Content-Type")!="application/json"
                or self.headers.get("X-Local-Form")!=token):
                return self.send(403)
            try:
                size=int(self.headers.get("Content-Length","0"))
                if not 0<size<=4096:return self.send(400)
                request=json.loads(self.rfile.read(size))
                if not isinstance(request,dict):return self.send(400)
            except ValueError:
                return self.send(400)
            return self.game(request)
    return HTTPServer(("127.0.0.1",0),Page)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("db",type=Path)
    p.add_argument("--author",type=int,required=True)
    p.add_argument("--actor",type=int)
    p.add_argument("--work",type=int,default=1)
    a=p.parse_args()
    if os.environ.get("AIWORLD_GAMES")!="1":p.error("AIWORLD_GAMES=1 required")
    if not a.db.is_file():p.error("Choose a test copy")
    with server(**vars(a)) as http:
        print(f"http://127.0.0.1:{http.server_port}/",flush=True)
        http.serve_forever()
