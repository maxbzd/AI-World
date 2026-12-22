"""Run five local, seeded, year-long simulations. Never touches an existing profile.
AIWORLD_HOME=$PWD python3 scripts/benchmark_life.py target/debug/AIWorld
"""
from collections import Counter, defaultdict
import json
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request


def run(base, home, seed):
    def api(path, body=None):
        payload = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(base + path, data=payload, headers={
            'Content-Type': 'application/json', 'X-AIWorld': '1'
        })
        with urllib.request.urlopen(req, timeout=180) as response:
            return json.load(response)

    api('/app/api/settings', {'mode': 'mock'})
    info = api('/app/api/worlds', {'name': f'Год {seed}', 'seed': seed, 'residents': 10})
    assert info['opened']
    for days in (7, 23, 335):
        api('/api/run', {'days': days})
    world = api('/api/world')
    profiles = {i: api(f'/api/resident/{i}')['personal'] for i in range(1, 11)}
    stats = api('/api/stats')
    actions = Counter()
    by_style = defaultdict(Counter)
    individuals = defaultdict(Counter)
    calendar = Counter()
    refused = Counter()
    path = home / 'worlds' / info['id'] / 'world.db'
    db = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
    try:
        for row, in db.execute("SELECT payload FROM events ORDER BY seq"):
            ev = json.loads(row)
            if ev['type'] == 'effects' and ev.get('cause') == 'Встреча':
                changes = [d['record'] for _, d in ev['effects']
                           if d.get('record', {}).get('change') == 'calendar']
                assert len(changes) == 2 and changes[0]['attended'] == changes[1]['attended']
                calendar['held' if changes[0]['attended'] else 'missed'] += 1
            if ev['type'] != 'action_resolved':
                continue
            for action in ev['actions']:
                p = action['primitive']
                if not action['ok']:
                    if p['kind'] == 'leisure':
                        refused[action['note']] += 1
                    continue
                kind = p['kind']
                if kind == 'leisure':
                    kind = p['activity']
                    if ev['id'] in profiles:
                        by_style[profiles[ev['id']]['style']][kind] += 1
                        individuals[ev['id']][kind] += 1
                actions[kind] += 1
    finally:
        db.close()
    return dict(seed=seed, digest=world['digest'], stats=stats, actions=actions,
                calendar=calendar, refused=refused, by_style=by_style,
                people=[dict(id=i, style=p['style'], actions=individuals[i],
                             active=sum(s['state']['minutes'] > 0 for s in p['skills']))
                        for i,p in profiles.items()])


def main():
    with tempfile.TemporaryDirectory() as location:
        home = Path(location)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        base = f'http://127.0.0.1:{port}'
        (home/'settings.json').write_text('{"check_updates":false}')
        app = subprocess.Popen([sys.argv[1], '--data', location, '--no-browser',
                                '--port', str(port), '--session-settings'], stdout=sys.stderr)
        try:
            for _ in range(100):
                try:
                    with urllib.request.urlopen(base+'/app/api/ping',timeout=2):
                        break
                except OSError:
                    time.sleep(.2)
            results = []
            for seed in (4, 7, 16, 42, 123):
                results.append(run(base,home,seed))
                print('Completed', seed, file=sys.stderr)
            print(json.dumps(results, ensure_ascii=False, indent=2))
        finally:
            app.terminate()
            app.wait()


if __name__ == '__main__':
    main()
