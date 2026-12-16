"""Ephemeral local microphone check: no real game, accounts, editor, logs or uploads."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

UI = Path(__file__).resolve().parents[3] / 'app/ui'
INDEX = """<!doctype html><html lang="ru" translate="no">
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI World · Проверка микрофона</title><link rel="icon" href="data:,">
<style>
:root{color-scheme:dark;font:16px/1.5 system-ui;color:#e7eff4;background:#0e1821}
main{max-width:44rem;margin:4vh auto;padding:1rem}
h1{font-size:1.4rem} h1,summary{color:#f2ca87}
button,select,textarea{font:inherit;background:#192c3b;color:inherit;border:1px solid #537085;
border-radius:8px;padding:.5rem;max-width:100%;box-sizing:border-box;margin:.25rem 0}
textarea{width:100%}button,summary{cursor:pointer}button:disabled{opacity:.5;cursor:not-allowed}
[hidden]{display:none!important} [role=status]{display:block;color:#96dcff} details{margin:.6rem 0}
</style><main>
<h1>Проверка микрофона · только на устройстве</h1>
<p>Это не игра. Досье и сохранения не открываются. Здесь нет отправки редактору.
Выберите локальный .awv, язык и разрешите микрофон. Используйте вымышленные данные.</p>
<p>Например: «Ему не тридцать, а сорок». Остановите запись и нажмите
«Распознать на устройстве». Сверьте каждое слово и попробуйте исправить одну цифру.</p>
<label>Пробный текст
<textarea maxlength="6000" rows="5" autocomplete="off" autocorrect="off" spellcheck="false"></textarea>
</label>
<div class="studio-voice"></div>
<button id="clear" type="button">Отменить и очистить</button>
<p>После проверки закройте вкладку, в терминале нажмите Ctrl+C.
Стенд не сохраняет звук или текст. Для приватности используйте чистый профиль без расширений.</p>
</main><script type="module" src="/boot.js"></script></html>"""
BOOT = """
import {mountVoice, cancelVoice} from './studio-voice.js';
const field = document.querySelector('textarea');
const host = document.querySelector('.studio-voice');
function clear() {
  cancelVoice();
  field.value = '';
  field.dispatchEvent(new Event('input', {bubbles:true}));
  field.focus();
}
clear();
mountVoice(host, field, {worldId:'mic-test', revision:'isolated', ready:false});
document.querySelector('#clear').onclick = clear;
addEventListener('pagehide', clear);
"""
# Same read-only revision handshake as Studio, against a fixed marker, never a game endpoint.
FILES = {
    '/': ('text/html', INDEX),
    '/boot.js': ('text/javascript', BOOT),
    '/api/world': ('application/json', '{"world_id":"mic-test","digest":"isolated"}'),
}


class Check(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.headers.get('Host') != f'127.0.0.1:{self.server.server_port}' or self.path not in FILES:
            return self.send_error(404)
        kind, body = FILES[self.path]
        data = body.encode()
        self.send_response(200)
        self.send_header('Content-Type', kind + '; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Permissions-Policy', 'microphone=(self), camera=()')
        self.send_header('Content-Security-Policy',
                         "default-src 'none'; script-src 'self' blob: 'wasm-unsafe-eval'; "
                         "worker-src 'self' blob:; connect-src 'self'; style-src 'unsafe-inline'; "
                         "img-src data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)


class Loopback(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        # No traceback or request logging, including broken pipes on cancellation.
        pass


def server():
    for name in ['studio-voice.js', 'voice-local.js', 'voice-local-worker.js', 'voice-review.js']:
        FILES['/' + name] = ('text/javascript', (UI / name).read_text(encoding='utf-8'))
    return Loopback(('127.0.0.1', 0), Check)


if __name__ == '__main__':
    with server() as http:
        print(f'http://127.0.0.1:{http.server_port}/  (Ctrl+C)', flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
