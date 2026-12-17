"""Functional regression: real local server, disposable profiles, no network models."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from decimal import Decimal
import json
import secrets
import sqlite3
import sys
import tempfile
import threading
import time

from desktop import Desktop, cash_request

API = '/api/god'


def keyed(app, amount):
    return dict(confirmation=dict(**app.snap()['god_context'], id=secrets.token_hex(16)),
                command=cash_request(amount))


def dbstate(app, wid):
    with closing(sqlite3.connect(app.db(wid).as_uri() + '?mode=ro', uri=True)) as db:
        return (db.execute('SELECT seq,t,kind,payload FROM events ORDER BY seq').fetchall(),
                db.execute('SELECT key,value FROM meta ORDER BY key').fetchall())


def assert_entry(app, wid, pristine, cash, amount, n):
    events, meta = dbstate(app, wid)
    assert events[:len(pristine)] == pristine
    got = events[len(pristine):]
    assert len(got) == n and app.cash() == cash + amount * n
    # A pointer isn't a second cash journal; all amounts come from the events.
    assert len([1 for k, _ in meta if k.startswith('god-confirm:')]) == n
    # Independent reconstruction from the one opening Born row and all
    # subsequent records, without trusting the API projection of the balance.
    births = [json.loads(payload) for _, _, kind, payload in pristine if kind == 'born']
    initial, = [row['cash_minor'] for row in births if row['id'] == 1]
    assert cash == initial
    calculated = initial
    for _, at, kind, raw in got:
        assert kind == 'god' and at == app.snap()['now_minutes']
        event = json.loads(raw)
        calculated += Decimal(str(event['ops'][0]['uah'])) * 100
        req = cash_request(amount)
        for field in req:
            assert req[field] == event[field]
    assert calculated == app.cash()
    return [app.cash() - cash, len(got)]


def simultaneous(app, body):
    barrier = threading.Barrier(8)

    def send(_):
        barrier.wait(5)
        return app.call(API, body)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(send, range(8)))
    assert sum(r['replayed'] for r in results) == 7
    assert len({r['seq'] for r in results}) == 1
    return len(results)


def run(exe, old, seed, amount):
    with tempfile.TemporaryDirectory() as data:
        # Use an original build to create a real, old-format save.
        with Desktop(old, data) as base:
            src = base.create(seed)
            original = dbstate(base, src)
            pristine = original[0]
            cash = base.cash()
            retry, other, concurrent, broken = [base.copy(src) for _ in range(4)]
        app = Desktop(exe, data)
        result = dict(seed=seed, amount_minor=amount)
        with app:
            app.open(retry)
            assert app.cash() == cash and dbstate(app, retry)[0] == pristine
            body = keyed(app, amount)
            app.lost(retry, body)
        with app:
            app.open(retry)
            result['after_kill'] = assert_entry(app, retry, pristine, cash, amount, 1)
            first = app.call(API, body)
            assert first['replayed'] and first['seq'] == app.journal(retry)[-1][0]
            assert first['id'] == body['confirmation']['id'] and first['touched'] == 1
            result['manual_retry'] = assert_entry(app, retry, pristine, cash, amount, 1)
            old_state = dbstate(app, retry)
            app.call(API, dict(**cash_request(amount), confirmation=None), 400)
            app.call(API, dict(**cash_request(amount), operation_id='bad'), 400)
            for change in [dict(note='other'), dict(targets=[2]), dict(targets='all'),
                           dict(ops=[dict(op='add_cash', uah=amount / 100 + 1)])]:
                changed = deepcopy(body)
                changed['command'].update(change)
                app.call(API, changed, 409)
            stale = deepcopy(body)
            stale['confirmation']['id'] = secrets.token_hex(16)
            app.call(API, stale, 412)
            for bad in [dict(id=''), dict(id=None)]:
                malformed = deepcopy(body)
                malformed['confirmation'].update(bad)
                app.call(API, malformed, 400)
            for patch in [dict(targets=[1, 1]), dict(targets=[1, 999999]),
                          dict(ops=[dict(op='add_cash', uah=1.234)])]:
                invalid = keyed(app, amount)
                invalid['command'].update(patch)
                app.call(API, invalid, 400)
            assert dbstate(app, retry) == old_state and app.cash() == cash + amount
            result['changed_stale_invalid'] = 'no write'
            second = keyed(app, amount)
            assert not app.call(API, second)['replayed']
            assert app.call(API, body) == first
            result['two_intents'] = assert_entry(app, retry, pristine, cash, amount, 2)
            app.open(other)
            before = dbstate(app, other)
            app.call(API, body, 412)
            assert dbstate(app, other) == before and app.cash() == cash
            # Equal controls: no change to event bytes or future decisions.
            app.call(API, cash_request(amount))
            app.call('/api/run', dict(days=7))
            reference = (app.snap()['digest'], app.journal(other))
            app.open(concurrent)
            req = keyed(app, amount)
            result['deliveries'] = simultaneous(app, req)
            result['concurrent'] = assert_entry(app, concurrent, pristine, cash, amount, 1)
            clone = app.copy(concurrent)
            app.open(clone)
            cloned = dbstate(app, clone)
            app.call(API, req, 412)
            assert dbstate(app, clone) == cloned
            app.open(concurrent)
            app.call('/api/run', dict(days=7))
            assert (app.snap()['digest'], app.journal(concurrent)) == reference
            later = dbstate(app, concurrent)
            assert app.call(API, req)['replayed']
            assert dbstate(app, concurrent) == later
            result['week_equal_events'] = len(reference[1])
            result['index_bytes'] = sum(len(k) + len(v) for k,v in later[1] if k.startswith('god-confirm:'))
            app.open(broken)
            pre = keyed(app, amount)
            unchanged = dbstate(app, broken)
            with closing(sqlite3.connect(app.db(broken))) as lock:
                # Hold SQLite's write lock: kill after sending, before commit.
                lock.execute('BEGIN IMMEDIATE')
                with closing(app.send(API, pre)):
                    time.sleep(.2)
                    app.stop()
                lock.rollback()
            assert dbstate(app, broken) == unchanged
        with closing(sqlite3.connect(app.db(broken))) as fault:
            # Interrupt between writing the event and indexing the receipt.
            fault.execute("""CREATE TRIGGER injected_failure BEFORE INSERT ON meta
                             WHEN NEW.key LIKE 'god-confirm:%'
                             BEGIN SELECT RAISE(ABORT, 'synthetic interruption'); END""")
        with app:
            app.open(broken)
            app.call(API, pre, 500)
            assert dbstate(app, broken) == unchanged and app.cash() == cash
        with closing(sqlite3.connect(app.db(broken))) as fault:
            fault.execute('DROP TRIGGER injected_failure')
        with app:
            app.open(broken)
            assert not app.call(API, pre)['replayed']
            result['after_two_aborts'] = assert_entry(app, broken, pristine, cash, amount, 1)
            app.open(retry)
            assert app.call(API, body) == first
            assert_entry(app, retry, pristine, cash, amount, 2)
            assert dbstate(app, src) == original
            result['source_unchanged'] = True
        # Backward read: original program re-opens a new save.
        with Desktop(old, data) as base:
            base.open(retry)
            assert_entry(base, retry, pristine, cash, amount, 2)
            # The envelope cannot accidentally downgrade on an older server.
            base.call(API, body, 400)
            assert_entry(base, retry, pristine, cash, amount, 2)
            result['old_reader'] = True
        return result


if __name__ == '__main__':
    first = int(sys.argv[3])
    print(json.dumps([run(sys.argv[1], sys.argv[2], first + i, amount)
                      for i, amount in enumerate((-12345, 1337))], indent=2))
