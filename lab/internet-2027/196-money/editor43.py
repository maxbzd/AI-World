"""Independent #43 comparison. No #43 sources are copied into this PR."""
import json
from pathlib import Path
import sys
import tempfile

from check import Desktop, cash_request, dbstate, keyed

API = '/api/god'
EDITOR = API + '/editor'


def preview(app, amount):
    old = app.call(EDITOR, dict(targets=[1]))
    change = dict(targets=[1], revision=old['revision'], changes={'add': amount / 100})
    planned = app.call(EDITOR, change)
    assert planned['revision'] == old['revision'] and planned['rows']
    return change


def run(exe, root, seed, amount, joint):
    with tempfile.TemporaryDirectory() as data:
        app = Desktop(exe, data, root)
        with app:
            src = app.create(seed)
            wid = app.copy(src)
            app.open(wid)
            before = app.cash()
            pristine = app.journal(wid)
            plan = preview(app, amount)
            backup = app.copy(wid)
            do = dict(plan, apply=True, backup_id=backup)
            first = app.call(EDITOR, do)
            assert first['ok'] and first['backup'] == backup
            assert app.journal(backup) == pristine
            confirmed = dbstate(app, wid)
            app.call(EDITOR, do, 409)
            assert confirmed == dbstate(app, wid)
            assert app.cash() == before + amount and len(confirmed[0]) == len(pristine) + 1
            old = preview(app, amount)
            backup2 = app.copy(wid)
            assert old['revision'] != plan['revision']
            req = keyed(app, amount) if joint else cash_request(amount)
            app.call(API, req)
            repeat = app.call(API, req)
            if joint:
                assert repeat['replayed']
            latest = dbstate(app, wid)
            app.call(EDITOR, dict(old, apply=True, backup_id=backup2), 409)
            assert latest == dbstate(app, wid)
            assert app.journal(backup2) == confirmed[0]
            if joint:
                stale = keyed(app, amount)
                fresh = preview(app, amount)
                app.call(EDITOR, dict(fresh, apply=True, backup_id=app.copy(wid)))
                current = dbstate(app, wid)
                app.call(API, stale, 412)
                assert app.call(API, req)['replayed']
                assert current == dbstate(app, wid)
        with app:
            app.open(wid)
            assert app.cash() == before + 3 * amount
            assert len(app.journal(wid)) == len(pristine) + 3
            assert app.journal(src) == pristine
            return dict(mode='joint' if joint else '43', seed=seed, editor=[amount, 1],
                        editor_repeat=409, stale_editor=409,
                        god_after_repeat=[amount if joint else 2 * amount,
                                          len(latest[0]) - len(confirmed[0])],
                        keyed_stale=412 if joint else None,
                        restored=[app.cash() - before, 3])


if __name__ == '__main__':
    start = int(sys.argv[3])
    print(json.dumps([run(sys.argv[1], Path(sys.argv[2]).resolve(), start + i,
                          amount, '--joint' in sys.argv)
                      for i, amount in enumerate((-12345, 1337))], indent=2))
