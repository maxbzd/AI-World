"""A real loopback caller disconnects while a second WS observer watches the whole run."""
import argparse
from http.client import HTTPConnection
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'lab/world-v5/53-scale'))
from desktop import create_world, session, check
from measure import audit


def test(exe, seed):
    with TemporaryDirectory(prefix='cancel72-') as tmp:
        data = Path(tmp).resolve()
        with session(exe, data) as (call, base):
            wid, _ = create_world(call, 500, seed)

            def request(path):
                conn = HTTPConnection(base.removeprefix('http://'), timeout=30)
                conn.request('POST', path, b'{"days":31}' if path == '/api/run' else b'{}',
                             {'Content-Type': 'application/json', 'X-AIWorld': '1'})
                return conn

            with connect(base.replace('http:', 'ws:') + '/ws', proxy=None,
                         compression=None, max_size=64 << 20) as observer:
                def receive():
                    return json.loads(observer.recv(timeout=60))
                hello = receive()
                check(hello['type'] == 'hello', 'no WS hello')
                cursor = hello['last_seq']
                call('/api/run', {'days': 0}, reject=b'not later')
                check(receive()['type'] == 'run_started', 'no attempt')
                check(receive()['type'] == 'run_failed', 'silent invalid request')

                caller = request('/api/run')
                try:
                    check(receive()['type'] == 'run_started', 'run not accepted')
                finally:
                    caller.close()
                rejected = []
                for endpoint in ['/api/run', '/app/api/world/close', '/app/api/quit']:
                    conn = request(endpoint)
                    try:
                        response = conn.getresponse()
                        check(response.status == 409, (endpoint, response.status))
                        rejected.append(endpoint)
                    finally:
                        conn.close()
                msg = receive()
                while msg['type'] == 'events':
                    for event in msg['events']:
                        cursor += 1
                        check(event['seq'] == cursor, 'WS gap')
                    check(cursor == msg['last_seq'], 'WS cursor')
                    msg = receive()
                check(msg['type'] == 'state' and msg['world']['now_minutes'] == 31 * 1440, 'missing state')
                check(receive()['type'] == 'run_finished', 'missing finish')
                world = call('/api/world')
                check(world == msg['world'], 'WS/HTTP divergence')
            check(call('/app/api/world/close', {})['ok'], 'cannot close idle world')
            call(f'/app/api/worlds/{wid}/open', {})
            check(world == call('/api/world'), 'close + reopen changed state')
            call('/api/run', {'days': 1})
            check(call('/api/world')['now_minutes'] == 32 * 1440, 'guard leaked')
        db, = data.rglob('world.db')
        journal = audit(db)
        return dict(exe=exe.name, seed=seed, conflict=rejected, day31=world['digest'],
                    day31_seq=cursor, day32_journal=journal['events'])


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('executable', type=Path, nargs='+')
    p.add_argument('--seed', type=int, default=72031)
    args = p.parse_args()
    baseline = None
    for exe in args.executable:
        result = test(exe.resolve(), args.seed)
        print(json.dumps(result), flush=True)
        if baseline is not None:
            check(baseline == result['day32_journal'], 'different day-32 journal')
        baseline = result['day32_journal']
