"""Run the desktop engine against two local model fixtures, with no external keys.
Usage from the project root: AIWORLD_HOME=$PWD python scripts/smoke_residents.py target/debug/AIWorld
"""
from collections import Counter
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
from urllib.request import Request, urlopen


class Models(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        system, prompt = [m['content'] for m in payload['messages']]
        model = payload['model']
        answer = dict(thought='Вернусь к заметкам', intents=[])
        if 'A check-in is due' in prompt:
            self.server.counts[model, 'deadline'] += 1
            action = dict(kind='review', id=1, update='Готов черновик')
            answer['intents'] = [dict(wish='Закрыть план', actions=[action])]
        elif 'Archive search for' in prompt:
            self.server.counts[model, 'searched'] += 1
            action = dict(kind='plan', goal='Новый рассказ', next='Написать черновик', days=1)
            answer['intents'] = [dict(wish='Запланировать рассказ', actions=[action])]
        elif 'If a past detail matters' in prompt and 'lookup field' in system:
            self.server.counts[model, 'search'] += 1
            answer = dict(lookup='рассказ')
        else:
            self.server.counts[model, 'normal'] += 1
        data = json.dumps(dict(model=model, choices=[dict(message=dict(content=json.dumps(answer)))])).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def call(path, body=None):
    req = Request(base + path, data=None if body is None else json.dumps(body).encode(),
                  headers={'Content-Type': 'application/json', 'X-AIWorld': '1'})
    with urlopen(req, timeout=60) as response:
        return json.load(response)


if __name__ == '__main__':
    with TemporaryDirectory() as temp, HTTPServer(('127.0.0.1', 0), Models) as provider:
        provider.counts = Counter()
        Thread(target=provider.serve_forever, daemon=True).start()
        names = ['planner', 'reviewer']
        models = [dict(name=n, model=n, base_url=f'http://127.0.0.1:{provider.server_port}/v1', rpm=600)
                  for n in names]
        Path(temp, 'settings.json').write_text(json.dumps(dict(check_updates=False, mode='mock')))
        base = 'http://127.0.0.1:18873'
        app = subprocess.Popen([sys.argv[1], '--data', temp, '--port', '18873', '--no-browser'])
        try:
            for _ in range(80):
                if app.poll() is not None:
                    raise RuntimeError('Application exited')
                try:
                    if call('/app/api/ping')['pid'] == app.pid:
                        break
                except OSError:
                    pass
                time.sleep(.2)
            else:
                raise RuntimeError('Application unreachable')
            call('/app/api/worlds', dict(name='Memory', residents=10, seed=4))
            config = dict(mode='models', parallel=0, allow_lookup=True,
                          custom=models, routes=dict(reflect='planner', urgent='reviewer'),
                          keys={f'CUSTOM_{n.upper()}_API_KEY':'fixture' for n in names}, enabled=names)
            saved = call('/app/api/settings', config)
            assert saved['allow_lookup'] and saved['routes'] == config['routes']
            for _ in range(7):
                call('/api/run', dict(days=1))
                if provider.counts['planner','searched']:
                    break
            first = [call('/api/resident/'+str(i)) for i in range(1,11)]
            assert any((d.get('reflection') or {}).get('lookup')=='рассказ' for d in first)
            call('/api/run', dict(days=7))
            counts = provider.counts
            assert counts['planner','search'] == counts['planner','searched'] > 0, counts
            assert counts['reviewer','deadline'] > 0 and not counts['planner','deadline'], counts
            residents = [call('/api/resident/'+str(i)) for i in range(1,11)]
            assert any((d.get('reflection') or {}).get('source')=='reviewer' for d in residents)
            before = counts['planner','search']
            call('/app/api/settings', dict(allow_lookup=False))
            call('/api/run', dict(days=7))
            assert counts['planner','normal'] and counts['planner','search']==before, counts
            print('Personal archive, model routing, source attribution and opt-out OK', counts)
        finally:
            app.terminate()
            app.wait()
            provider.shutdown()
