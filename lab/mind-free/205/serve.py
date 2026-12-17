"""One local ephemeral provider session; never sends a request or applies a game action."""
import argparse
import datetime as dt
import hmac
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from local_weights import load, require, valid_reflection

FIXTURE = {"thought":"Проверка связи с локальным стендом.","intents":["Отдохнуть после смены."]}
IDS={"mock":"mind205-mock","base":"mind205-base","adapter":"mind205-adapter"}

class Ticket:
    """One attempted inference per session, a shared UTC daily ledger across restarts."""
    def __init__(self,path,limit):
        require(type(limit) is int and 1<=limit<=100,"budget")
        self.db=sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS spend(day TEXT PRIMARY KEY,n INTEGER NOT NULL)")
        self.limit=limit
        self.spent=False
    def take(self):
        if self.spent:return 409
        day=dt.datetime.now(dt.timezone.utc).date().isoformat()
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            n=self.db.execute("SELECT n FROM spend WHERE day=?",(day,)).fetchone()
            if n and n[0]>=self.limit:return 429
            self.db.execute("INSERT INTO spend VALUES(?,1) ON CONFLICT(day) DO UPDATE SET n=n+1",(day,))
        self.spent=True
        return 200

def result(code, obj):return code,json.dumps(obj,ensure_ascii=False,allow_nan=False).encode()
def response(content,model):
    return result(200,{"model":model,"choices":[{"message":{"role":"assistant","content":content},"finish_reason":"stop"}]})

def check_request(d,model):
    require(isinstance(d,dict) and d.get("model")==model,"wrong model")
    require(not(set(d)-{"model","messages","temperature","max_tokens","response_format"}),"unknown request")
    m=d.get("messages")
    require(isinstance(m,list) and len(m)==2 and all(isinstance(x,dict) for x in m)
            and [x.get("role") for x in m]==["system","user"]
            and all(isinstance(x.get("content"),str) and x["content"].strip() for x in m),"messages")
    require(type(d.get("max_tokens")) is int and 0<d["max_tokens"]<=16384,"token limit")
    require(type(d.get("temperature")) in (int,float) and 0<=d["temperature"]<=2,"temperature")
    require(d.get("response_format",{"type":"json_object"})=={"type":"json_object"},"JSON mode")
    return m

class State:
    def __init__(self,model,token,ticket,factory,fault=None):
        require(len(token)>=16 and token.isascii() and not token.isspace(),"ephemeral local token needed")
        self.model,self.token,self.ticket,self.factory,self.fault=model,token,ticket,factory,fault
        self.meta=[]
    def post(self,body):
        try:
            d=json.loads(body); messages=check_request(d,self.model)
        except (ValueError,KeyError,TypeError):return result(400,{"error":"request mismatch"})
        status=self.ticket.take()
        if status!=200:return result(status,{"error":"session spent" if status==409 else "UTC budget"})
        self.meta.append({"model":self.model,"roles":[m["role"] for m in messages],
                          "temperature":d["temperature"],"max_tokens":d["max_tokens"],
                          "json_mode":"response_format" in d})
        print(json.dumps(self.meta[-1]),flush=True)
        if self.fault in ("429","cold"):return result(429 if self.fault=="429" else 503,{"error":"simulated"})
        if self.fault=="partial":return 200,b'{"choices":['
        if self.fault=="timeout":time.sleep(2)
        try:
            content=self.factory()(messages,d["max_tokens"])
            valid_reflection(content)
        except Exception:return result(422,{"error":"no complete game response"})
        return response(content,self.model)

class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup();self.connection.settimeout(2)
    def log_message(self,*args):pass
    def write_response(self,r):
        code,b=r
        self.send_response(code);self.send_header("Content-Type","application/json")
        self.send_header("Cache-Control","no-store")
        if code==429:self.send_header("Retry-After","1")
        self.send_header("Content-Length",str(len(b)));self.end_headers()
        try:self.wfile.write(b)
        except (BrokenPipeError,ConnectionResetError):pass
    def do_GET(self):self.route(False)
    def do_POST(self):self.route(True)
    def route(self,post):
        s=self.server.state
        if not hmac.compare_digest(self.headers.get("Authorization","").encode("latin1"),("Bearer "+s.token).encode()):
            return self.write_response(result(401,{"error":"unauthorized"}))
        if not post and self.path=="/v1/models":
            return self.write_response(result(200,{"data":[{"id":s.model}]}))
        if not post or self.path!="/v1/chat/completions":return self.write_response(result(404,{"error":"route"}))
        size=self.headers.get("Content-Length","")
        if self.headers.get("Transfer-Encoding") or not re.fullmatch(r"[0-9]{1,6}",size) or not 1<=int(size)<=96*1024:
            return self.write_response(result(413,{"error":"size"}))
        self.write_response(s.post(self.rfile.read(int(size))))

def setup(port,state):
    http=HTTPServer(("127.0.0.1",port),Handler)
    http.state=state
    return http

def run(argv=None):
    p=argparse.ArgumentParser()
    p.add_argument("--profile",choices=list(IDS),default="mock")
    p.add_argument("--snapshot",type=Path)
    p.add_argument("--adapter",type=Path);p.add_argument("--approved-sha256")
    p.add_argument("--ledger",type=Path,required=True)
    p.add_argument("--port",type=int,default=18205);p.add_argument("--idle",type=int,default=180)
    p.add_argument("--daily",type=int,default=3)
    p.add_argument("--simulate",choices=["429","cold","partial","timeout"])
    a=p.parse_args(argv)
    require(1<=a.idle<=600,"idle");require(0<=a.port<65536,"port")
    if a.profile!="mock": require(a.snapshot and not a.simulate,"snapshot required")
    if a.profile=="adapter":require(a.adapter and re.fullmatch("[0-9a-f]{64}",a.approved_sha256 or ""),"reviewed artifact required")
    else:require(not a.adapter and not a.approved_sha256,"adapter only with adapter profile")
    factory=(lambda:lambda messages,limit:json.dumps(FIXTURE,ensure_ascii=False)) if a.profile=="mock" else lambda:load(a.snapshot,a.adapter,a.approved_sha256)
    t=Ticket(a.ledger,a.daily)
    s=State(IDS[a.profile],os.environ.get("MIND205_TOKEN",""),t,factory,a.simulate)
    try:
        with setup(a.port,s) as h:
            h.timeout=.25
            print(json.dumps({"port":h.server_port,"model":s.model,"idle":a.idle}),flush=True)
            until=time.monotonic()+a.idle
            while time.monotonic()<until:h.handle_request()
    finally:
        t.db.close()
        print(json.dumps({"accepted":s.meta}),flush=True)

if __name__=="__main__":run()
