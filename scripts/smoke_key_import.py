"""Exercise the 50th slot in a temporary app session with synthetic data and a localhost model."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
from subprocess import Popen
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers['Content-Length']))
        self.server.calls += 1
        assert self.headers['Authorization'] == 'Bearer synthetic-slot-50'
        data = json.dumps({'choices': [{'message': {'content': '{"thought":"OK","intents":[]}'}}]}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def call(path, body=None):
    req = Request('http://127.0.0.1:18876/app/api/' + path,
                  data=json.dumps(body).encode() if body is not None else None,
                  headers={'Content-Type': 'application/json', 'X-AIWorld': '1'})
    with urlopen(req, timeout=15) as response:
        return json.load(response)


if __name__ == '__main__':
    with TemporaryDirectory() as data, HTTPServer(('127.0.0.1', 0), Fixture) as provider:
        provider.calls = 0
        Thread(target=provider.serve_forever, daemon=True).start()
        settings = Path(data, 'settings.json')
        settings.write_text('{"mode":"mock","keys":{"GROQ_API_KEY":"original"}}')
        before = settings.read_bytes()
        app = Popen([sys.argv[1], '--no-browser', '--session-settings', '--data', data, '--port', '18876'])
        try:
            for _ in range(100):
                if app.poll() is not None:
                    raise RuntimeError('Application exited')
                try:
                    if call('ping')['pid'] == app.pid:
                        break
                except OSError:
                    time.sleep(.1)
            else:
                raise RuntimeError('Application unreachable')
            assert call('state')['session_settings'] and call('state')['keys'] == 0
            model = dict(name='local', model='local', base_url=f'http://127.0.0.1:{provider.server_port}/v1')
            call('settings', dict(custom=[model], enabled=['local']))
            env = 'CUSTOM_LOCAL_API_KEY'
            lines = [f'synthetic-slot-{i}' for i in range(1, 51)]
            preview = call('settings/import-preview', dict(env=env, keys={}, lines=lines+[lines[4]]))
            assert preview['duplicates'] == 1 and len(preview['placements']) == 50
            assert call('state')['keys'] == 0
            slots = {env if n == 1 else f'{env}_{n}': lines[i] for i, n in preview['placements']}
            saved = call('settings', dict(keys=slots))
            assert saved['n_minds'] == 50 and 'synthetic-slot' not in json.dumps(saved)
            for path, body in [
                ('settings/test', dict(name='local', key=51)),
                ('settings/import-preview', dict(env=env, keys={}, lines=['extra'])),
                ('settings', dict(keys={env+'_51': 'extra'})),
            ]:
                try:
                    call(path, body)
                    raise AssertionError('51st slot accepted')
                except HTTPError as e:
                    assert e.code == 400
            assert provider.calls == 0
            assert call('settings/test', dict(name='local', key=50))['ok']
            assert provider.calls == 1
            assert settings.read_bytes() == before
            assert all(b'synthetic-slot' not in p.read_bytes() for p in Path(data).rglob('*') if p.is_file())
            print('Session isolation, 50 slots, deduplication, overflow and local model OK')
        finally:
            app.terminate()
            app.wait()
            provider.shutdown()
