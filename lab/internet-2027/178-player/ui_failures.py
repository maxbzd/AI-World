"""Chromium with explicit mocked transport: timeouts, read-only role switches, loss of reply.
Not evidence of an engine or native Windows run. No socket leaves localhost.
"""
import argparse, json, threading
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from functools import partial
from playwright.sync_api import sync_playwright
parser=argparse.ArgumentParser();parser.add_argument("--chromium",required=True);args=parser.parse_args()
root=Path(__file__).resolve().parents[3]
class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass
srv=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,directory=root/"viewer"))
threading.Thread(target=srv.serve_forever,daemon=True).start()
try:
 with sync_playwright() as pw:
  b=pw.chromium.launch(executable_path=args.chromium,args=["--no-sandbox","--disable-dev-shm-usage","--no-zygote","--disable-gpu"]);ctx=b.new_context();pg=ctx.new_page();requests=[];auth="a"*48;private="Синтетическое личное письмо";probe={"fail":True,"commit":{},"mode":"observer","offline":False}
  def route(r):
   rq=r.request;path=rq.url.split("/api/player",1)[1].split("?")[0];data=rq.post_data_json if rq.method=="POST" else None
   def send(obj):r.fulfill(status=200,content_type="application/json",body=json.dumps(obj))
   if probe["offline"]:r.abort();return
   if path=="/mode":
    probe["mode"]=data["mode"];send({"mode":data["mode"],"token":auth if data["mode"]=="player" else ""});return
   if path.startswith("/receipt/"):
    send({"receipt":probe["commit"].get(path.rsplit("/",1)[1])});return
   if path=="/act":
    requests.append(data);answer={"accepted":True,"reason":"ОК","cost_minutes":3};probe["commit"][data["request_id"]]=answer
    if probe["fail"]:probe["fail"]=False;r.abort();return
    send(answer);return
   full=probe["mode"]=="player" and rq.headers.get("x-aiworld-player")==auth
   s={"revision":19,"minute":101,"world_id":"synthetic","profile":{"id":3,"name":"Вымышленный","alive":True},"publications":[],"mode":"player" if full else "observer"}
   if full:s.update({"outbox":[{"at":100,"to":1,"text":private}],"wallet_minor":22000,"contacts":[{"id":1,"name":"Житель А"}],"catalog":["books_purchase"],"busy_until":0})
   send(s)
  pg.route("**/api/player**",route);pg.goto(f"http://127.0.0.1:{srv.server_port}/player.html");pg.locator("#panel").wait_for()
  for mode in ["god","observer","player"]:
   pg.locator("#"+mode).click();pg.wait_for_function("document.querySelector('#refresh').disabled===false")
  assert not requests;pg.locator("#work").wait_for();assert private in pg.locator("#mail").inner_text()
  pg.locator("#text").fill("Публичный текст");pg.locator("#submit").click();pg.locator("#retry").wait_for();pg.locator("#retry").click();pg.wait_for_function("document.querySelector('#status').textContent.includes('Выполнено')");assert len(requests)==2 and requests[0]==requests[1]
  probe["fail"]=True;pg.locator("#text").fill("Второй текст");pg.locator("#submit").click();pg.locator("#retry").wait_for();prior=len(requests);pg.reload();pg.locator("#panel").wait_for();assert not pg.locator("#work").is_visible()
  pg.locator("#player").click();pg.wait_for_function("document.querySelector('#status').textContent.includes('уже выполнено')");assert len(requests)==prior
  pg.locator("#observer").click();pg.wait_for_function("document.querySelector('#panel').hidden===false && document.querySelector('#mode').textContent==='Наблюдатель'");assert private not in pg.locator("body").inner_text()
  probe["offline"]=True;pg.locator("#refresh").click();pg.wait_for_function("document.querySelector('#panel').hidden===true");assert not pg.locator("#work").is_visible()
  print(json.dumps({"fixture":"mocked transport, Chromium","switch_commands":0,"identical_retry":True,"lost_response_after_reload":"reconciled without resend","offline_private_view":False}));b.close()
finally:srv.shutdown()
