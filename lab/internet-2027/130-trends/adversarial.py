"""Mutation sensitivity: cloned synthetic journals, not a user's worlds."""
from pathlib import Path
import os
import sqlite3
import subprocess
import sys
import tempfile


def attempt(binary, db):
    return subprocess.run([binary, 'report', '--db', db, '--sample', '0'],
                          capture_output=True,
                          env={k: v for k, v in os.environ.items() if not k.startswith('AIWORLD_')})


def main(binary, source):
    edits = {
        'stripped marker': "payload=json_remove(payload, '$.actions[0].trend')",
        'false parent': "payload=json_set(payload, '$.actions[0].trend.request.origin.parent.post_id', 9999)",
        'false actor': "subject=9999",
        'other world': "payload=json_set(payload, '$.actions[0].trend.request.world_id', 'another')",
        'unlinked clone': "payload=json_set(payload, '$.actions[0].trend.request.origin.kind', 'independent')",
        'charge twice': "payload=json_set(payload, '$.actions[0].minutes', 42)",
        'swap channel': "payload=json_set(payload, '$.actions[0].trend.request.channel.app_id', 89)",
        'changed clock': "t=t-1",
        'edited body': "payload=json_set(payload, '$.actions[0].effects[0][1].text', 'substituted')",
    }
    src = Path(source).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        for i, (name, sql) in enumerate(edits.items()):
            copy = Path(tmp, f'{i}.db')
            with sqlite3.connect(src.as_uri() + '?mode=ro', uri=True) as a, sqlite3.connect(copy) as b:
                a.backup(b)
            if attempt(binary, copy).returncode:
                raise ValueError('control already failed')
            with sqlite3.connect(copy) as b:
                changed = b.execute('UPDATE events SET ' + sql + ' WHERE seq = (SELECT seq FROM events '
                                    '''WHERE json_extract(payload, '$.actions[0].trend.request.origin.kind')='remix'
                                       ORDER BY seq LIMIT 1)''').rowcount
            probe = attempt(binary, copy)
            if changed != 1 or probe.returncode <= 0 or not probe.stderr or b'panicked' in probe.stderr:
                raise ValueError((name, changed, probe))
            print('rejected:', name)


if __name__ == '__main__':
    main(*sys.argv[1:])
