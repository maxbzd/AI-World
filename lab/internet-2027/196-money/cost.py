"""Descriptive local observations, not a performance claim. Linux + MockMind."""
import json
from pathlib import Path
import sys
import tempfile
from time import perf_counter

from check import API, Desktop, cash_request, keyed


def peak_kib(proc):
    status = Path(f'/proc/{proc.pid}/status').read_text()
    return int(next(x for x in status.splitlines() if x.startswith('VmHWM:')).split()[1])


def run(exe, seed, amount):
    with tempfile.TemporaryDirectory() as data:
        with Desktop(exe, data) as app:
            src = app.create(seed)
            copies = {label: app.copy(src) for label in ('control', 'one_legacy', 'one_keyed')}
            original = app.journal(src)
        outcome, histories = {}, {}
        for label, wid in copies.items():
            with Desktop(exe, data) as app:
                app.open(wid)
                before = app.snap()
                base = app.cash()
                payload = keyed(app, amount) if label == 'one_keyed' else cash_request(amount)
                started = perf_counter()
                if label != 'control':
                    app.call(API, payload)
                post = perf_counter() - started
                delta = app.cash() - base
                elapsed = app.snap()['now_minutes'] - before['now_minutes']
                assert delta == (0 if label == 'control' else amount) and elapsed == 0
                started = perf_counter()
                app.call('/api/run', dict(days=7))
                seconds = perf_counter() - started
                snap = app.snap()
                rows = app.journal(wid)
                histories[label] = snap['digest'], rows
                outcome[label] = dict(minor=delta, minutes=elapsed, events=len(rows),
                                      post_ms=None if label == 'control' else round(post * 1000, 2),
                                      week_ms=round(1000 * seconds, 2), peak_kib=peak_kib(app.proc))
                assert app.journal(src) == original
        assert histories['one_legacy'] == histories['one_keyed']
        return dict(seed=seed, **outcome)


if __name__ == '__main__':
    print(json.dumps([run(sys.argv[1], int(sys.argv[2]) + i, amount)
                      for i, amount in enumerate((-12345, 1337))], indent=2))
