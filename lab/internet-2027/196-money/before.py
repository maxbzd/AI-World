"""Red control. Successful exit means the unkeyed duplicate was reproduced."""
import json
import sys
import tempfile
from desktop import Desktop, cash_request


def run(exe, seed, amount):
    with tempfile.TemporaryDirectory() as data:
        app = Desktop(exe, data)
        with app:
            src = app.create(seed)
            retry, separate = app.copy(src), app.copy(src)
            pristine = app.journal(src)
            app.open(retry)
            cash = app.cash()
            req = cash_request(amount)
            app.lost(retry, req)
        with app:
            app.open(retry)
            once = app.cash() - cash
            first = len(app.journal(retry)) - len(pristine)
            app.call('/api/god', req)
            app.open(separate)
            for _ in range(2):
                app.call('/api/god', req)
        with app:
            got = []
            for wid in (retry, separate):
                app.open(wid)
                records = app.journal(wid)[len(pristine):]
                assert [r[2] for r in records] == ['god', 'god']
                got.append((app.cash() - cash, len(records)))
            assert (once, first) == (amount, 1) and got == [(2 * amount, 2)] * 2
            assert pristine == app.journal(src)
            return dict(seed=seed, amount_minor=amount, first=[once, first],
                        repeated=got[0], two_intents=got[1], source_unchanged=True)


if __name__ == '__main__':
    print(json.dumps([run(sys.argv[1], 196001, -12345),
                      run(sys.argv[1], 196002, 1337)], indent=2))
