"""Private archive boundary, only on local, disposable simulated material."""
from check import project
from desktop import launch
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile
import json
import sqlite3
import sys
import tempfile


def inspect(h, wid, full):
    res = h.api('/app/api/export', {'world': wid, 'include_db': full})
    archive = Path(res['path']).resolve()
    assert h.home.resolve() in archive.parents
    with ZipFile(archive) as package:
        assert package.testzip() is None
        db = 'world/world.db'
        assert (db in package.namelist()) == full
        for name in package.namelist():
            if name != db:
                content = package.read(name)
                for marker in ('Мозаика', 'Паруса', 'Огни', 'desktop-0'):
                    assert marker.encode() not in content, name
        if full:
            # Never open the app DB as the export: read a fresh copy of the archived bytes.
            check = h.home / 'verify-copy.db'
            check.write_bytes(package.read(db))
            with closing(sqlite3.connect(check.as_uri() + '?mode=ro', uri=True)) as conn:
                rows = [json.loads(t[0])['record']['request'] for t in conn.execute(
                    "SELECT payload FROM events WHERE kind='creative_v1' ORDER BY seq")]
                assert len(rows) == 14 and rows[0]['request_id'] == 'desktop-0'
                assert rows[1]['action']['title'] == 'Мозаика'
                assert rows[-1]['action']['kind'] == 'withdraw'
        return {'db': full, 'entries': len(package.namelist()), 'size': archive.stat().st_size}


def check(binary, seed):
    with tempfile.TemporaryDirectory() as tmp, launch(binary, tmp, True) as h:
        wid = h.make(seed)
        final = project(h, wid, True)
        exports = [inspect(h, wid, opt) for opt in (False, True)]
        copies = []
        for reseed in (False, True):
            twin = h.api('/app/api/worlds/'+wid+'/duplicate', dict(reseed=reseed))['id']
            assert twin != wid
            h.load(twin)
            assert h.api('/api/events')['head_seq'] >= final['state']['revision']
            for key in [wid, twin]:
                h.api('/app/api/creative', dict(world_id=key, op=dict(kind='read')), expect=409)
            h.load(wid)
            original = h.api('/app/api/creative', dict(world_id=wid, op=dict(kind='read')))
            assert original == final['state']
            copies.append(dict(reseed=reseed, original_unchanged=True, denied=2))
        print(json.dumps(dict(seed=seed, exports=exports, copies=copies)))


if __name__ == '__main__':
    check(sys.argv[1], int(sys.argv[2]))
