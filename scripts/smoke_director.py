"""Test both AI endpoints with an isolated local provider. No external keys."""
import base64
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread
import time
import urllib.request


class Fixture(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path.endswith('/images/generations'):
            assert body['model'] == 'portrait-test'
            result = {'data': [{'b64_json': image}]}
        else:
            context = json.loads(body['messages'][-1]['content'])
            assert context['scene']['director']
            assert context['message'] == 'Создай Миру'
            response = {'reply': 'Готово', 'people': [{'id': -1, 'changes': {'name': 'Мира'}}]}
            result = {'choices': [{'message': {'content': json.dumps(response)}}]}
        data = json.dumps(result).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(data)


def call(path, obj):
    request = urllib.request.Request(base + path, data=json.dumps(obj).encode(),
        headers={'X-AIWorld': '1', 'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


if __name__ == '__main__':
    image = base64.b64encode((Path(__file__).resolve().parents[1] / 'app/ui/art/icon.png').read_bytes()).decode()
    with tempfile.TemporaryDirectory() as temp, HTTPServer(('127.0.0.1', 0), Fixture) as provider:
        Thread(target=provider.serve_forever, daemon=True).start()
        custom = dict(name='demo', model='demo', base_url=f'http://127.0.0.1:{provider.server_port}/v1')
        settings = dict(keys={'CUSTOM_DEMO_API_KEY':'fixture'}, enabled=['demo'], custom=[custom], mode='models', check_updates=False)
        Path(temp, 'settings.json').write_text(json.dumps(settings))
        base = 'http://127.0.0.1:18871/app/api/'
        proc = subprocess.Popen([sys.argv[1],'--data',temp,'--port','18871','--no-browser'])
        try:
            for _ in range(60):
                if proc.poll() is not None:
                    raise RuntimeError('App exited early')
                try:
                    urllib.request.urlopen(base+'ping', timeout=1).close()
                    break
                except OSError:
                    time.sleep(.25)
            world = call('worlds', dict(name='Fixture',residents=10,seed=4,studio=True))
            route = 'studio/'+world['id']+'/'
            draft = call(route+'prepare',dict(offline=True))
            assert draft['editor']=='demo'
            req = dict(person=draft['people'][0],message='Создай Миру',history=[])
            reply = call(route+'chat',dict(req,scene=dict(director=True)))
            assert reply['people'][0]['changes']['name']=='Мира'
            assert call(route+'chat',dict(req,image_model='portrait-test'))['image']==image
            print('Director and image provider OK')
        finally:
            proc.terminate()
            proc.wait()
            provider.shutdown()
