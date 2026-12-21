"""Component test only, artificial transport. Separately run browser.py against the actual R6 server."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import json,threading,time
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
root=Path(__file__).resolve().parents[3]
slow=threading.Event();release=threading.Event();seen=[]
class Handler(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def send_body(self,b,kind='application/json',status=200):
  self.send_response(status);self.send_header('Content-Type',kind);self.end_headers();self.wfile.write(b)
 def do_GET(self):
  name=self.path.split('?')[0].split('/')[-1]
  if name in ('groups121.html','groups121.js'):self.send_body((root/'app/ui'/name).read_bytes(),'text/html; charset=utf-8' if name.endswith('html') else 'application/javascript; charset=utf-8')
  else:self.send_body(b'',status=404)
 def do_POST(self):
  d=json.loads(self.rfile.read(int(self.headers['Content-Length'])));seen.append(d['type']);a=d.get('actor',0)
  if a==2:slow.set();release.wait(6)
  if a==3:self.send_body(json.dumps({'error':'Нет доступа'}).encode(),status=400);return
  people=[{'id':i,'name':f'Житель {i}','district':'район'} for i in (1,2,3)]
  j={'enabled':True,'world':'a'*32,'revision':22,'minute':15,'people':people,'view':{'clubs':[{'id':10,'name':f'Приватный клуб {a}','surface':'vk','topic':'сад','district':'район','admin':a,'member':True,'posts':[]}],'district':'район'}}
  self.send_body(json.dumps(j).encode())
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);threading.Thread(target=server.serve_forever,daemon=True).start()
with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path=__import__('os').environ.get('CHROMIUM','/usr/bin/chromium'),headless=True,args=['--disable-gpu']);p=b.new_page()
 try:
  p.goto(f'http://127.0.0.1:{server.server_port}/groups121.html?id=x');p.get_by_role('heading',name='Приватный клуб 1').wait_for();p.locator('#who').select_option('2');assert slow.wait(3);assert 'Приватный клуб 1' not in p.locator('#clubs').inner_text();p.locator('#who').select_option('3');p.get_by_text('Нет доступа',exact=True).wait_for();release.set();p.wait_for_timeout(400);assert p.locator('#clubs').inner_text()=='';assert set(seen)=={'view'};assert p.locator('#controls').is_hidden()
  print('PASS: old projection cleared; late response ignored; error fails closed; no writes from reads')
 finally:release.set();b.close();server.shutdown()

