"""Run the desktop engine against two local model fixtures, with no external keys.
Usage from the project root: AIWORLD_HOME=$PWD python scripts/smoke_residents.py target/debug/AIWorld
"""
from collections import Counter
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import re
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
from urllib.request import Request, urlopen


def contract_reply(provider, prompt):
    # The local fixture only sees what the engine sends each side.
    actor = int(re.search(r'Your resident id: (\d+)', prompt).group(1))
    tag = 'Private contracts (id = deal): '
    orders = json.loads(prompt.split(tag, 1)[1].splitlines()[0]) if tag in prompt else []
    if orders and actor not in (1, 2):
        provider.leak = True
    if actor == 1 and not provider.offered:
        provider.offered = True
        return dict(op='offer', to=2, fee=150, days=7, brief='План встречи')
    if not orders:
        return None
    order = orders[0]
    deal = order['id']
    if order['phase'] == 'offered' and order['history'][-1]['author'] != actor:
        if actor == 2:
            return dict(op='counter', deal=deal, fee=200, days=10)
        return dict(op='accept', deal=deal)
    if order['phase'] == 'working' and actor == 2:
        return dict(op='deliver', deal=deal, text='В субботу в парке обсудим книги.')
    if order['phase'] == 'delivered' and actor == 1:
        return dict(op='pay', deal=deal)
    return None


class Models(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        system, prompt = [m['content'] for m in payload['messages']]
        model = payload['model']
        answer = dict(thought='Вернусь к заметкам', intents=[])
        if 'Priority: Финансовая подушка' in prompt:
            self.server.counts[model, 'strategy'] += 1
        if self.server.learning:
            actor = int(re.search(r'Your resident id: (\d+)', prompt).group(1))
            self.server.counts['learning', actor] += 1
            if 'leisure{' in system and 'Work topic' in prompt and 'missing company' in prompt:
                self.server.counts['learning','context'] += 1
            answer['intents'] = [dict(wish='Пора тренироваться', actions=[
                dict(kind='leisure', activity='practice', subject='negotiation')
            ])]
        elif self.server.trade:
            action = contract_reply(self.server, prompt)
            if action:
                self.server.counts['trade', action['op']] += 1
                answer['intents'] = [dict(wish='Согласовать встречу', actions=[dict(kind='society', **action)])]
        elif 'A check-in is due' in prompt:
            self.server.counts[model, 'deadline'] += 1
            action = dict(kind='review', id=1, update='Готов черновик')
            answer['intents'] = [dict(wish='Закрыть план', actions=[action])]
        elif 'Archive search for' in prompt:
            self.server.counts[model, 'searched'] += 1
            action = dict(kind='plan', goal='Новый рассказ', next='Написать черновик', days=1)
            goal = dict(kind='society', op='strategy', goal='Финансовая подушка',
                        metric='cash', target=10000000, days=365)
            answer['intents'] = [dict(wish='Запланировать рассказ', actions=[action, goal])]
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
        provider.learning = False
        provider.trade = provider.offered = provider.leak = False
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
            assert counts['reviewer','strategy'] > 0, counts
            assert any((d['society']['strategy'] or {}).get('goal') == 'Финансовая подушка' for d in residents)
            before = counts['planner','search']
            call('/app/api/settings', dict(allow_lookup=False))
            call('/api/run', dict(days=7))
            assert counts['planner','normal'] and counts['planner','search']==before, counts
            call('/api/god', dict(targets=[1,2], ops=[dict(op='set_age', years=30),
                 dict(op='set_cash', uah=50000), dict(op='set_stat', stat='energy', value=90)]))
            call('/api/god', dict(targets=[1], ops=[{'op':'set_relation','with':2,'value':0.7}]))
            provider.trade = True
            call('/api/run', dict(days=18))
            orders = [call('/api/resident/'+str(i))['society']['orders'] for i in (1,2,3)]
            assert not provider.leak and not orders[2]
            assert orders[0] and orders[0] == orders[1], counts
            deal = orders[0][0]
            assert deal['phase']=='paid' and [x['fee'] for x in deal['history']]==[150,200], (counts, deal)
            print('Archive, routing, strategy, opt-out and two-party negotiation OK', counts)
            provider.trade = False
            call('/app/api/settings', dict(mode='mock'))
            call('/app/api/worlds', dict(name='Practice', residents=10, seed=4))
            provider.learning = True
            call('/app/api/settings', dict(mode='models', allow_lookup=False, parallel=3))
            call('/api/resident/1/turn', dict(choice=dict(activity='book',subject='sales')))
            call('/api/run', dict(days=7))
            player = call('/api/resident/1')['personal']
            assert player['last']['activity']=='book' and player['pending'] is None
            assert not counts['learning',1], 'A queued human turn should skip the model request'
            assert counts['learning','context'] >= 8, counts
            trainee = call('/api/resident/3')['personal']
            skill = next(s for s in trainee['skills'] if s['id']=='negotiation')
            assert skill['state']['attempts']==1,skill
            call('/api/run', dict(days=7))
            assert counts['learning',1], 'The next weekly choice should be automatic again'
            print('Player turn, model context and practice OK')
        finally:
            app.terminate()
            app.wait()
            provider.shutdown()
