"""Construct matched native worlds; tampering is confined to disposable copies."""
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
from contextlib import closing

from lab_engine import execute


def require(ok, why):
    if not ok:
        raise RuntimeError(why)


def fingerprint(path):
    h = hashlib.sha256()
    with closing(sqlite3.connect(path)) as c:
        for row in c.execute('SELECT seq,t,kind,subject,payload FROM events ORDER BY seq'):
            h.update(json.dumps(row, separators=(',', ':')).encode() + b'\n')
    return h.hexdigest()


def compare(original, guard, seed, size, split=False):
    with tempfile.TemporaryDirectory(prefix='pay52-pair-') as d:
        old = Path(d) / 'old.db'
        new = Path(d) / 'new.db'
        data = execute(original, 'new', old, seed, size, 180)
        check = execute(guard, 'new', new, seed, size, 180)
        stamp = fingerprint(old)
        require(data == check and fingerprint(new) == stamp, f'pair {seed}')
        expected = {'digest': data['digest'], 'clock': 180 * 1440}
        require(execute(guard, 'reopen', old) == expected, 'read old R6')
        require(execute(original, 'reopen', new) == expected, 'read guarded save with R6')
        require(fingerprint(old) == stamp == fingerprint(new), 'open rewrote history')
        if split:
            resumed = Path(d) / 'split.db'
            execute(original, 'new', resumed, seed, size, 90)
            other = execute(guard, 'resume', resumed, 180)
            require(other == data and fingerprint(resumed) == stamp, f'split {seed}')
        data['sha256'] = stamp
        return data


def separate_work_extra(db, data):
    """Same amount twice to the same person on one day is NOT a duplicate wage."""
    with closing(sqlite3.connect(db)) as c:
        records = c.execute(
            "SELECT seq,t,payload FROM events WHERE kind='action_resolved' "
            "AND subject=8 AND t>=44640 AND t<46080 ORDER BY seq"
        ).fetchall()
    hits = []
    for seq, tick, raw in records:
        item = json.loads(raw)
        for step in item['actions']:
            if step['ok'] and step['primitive'].get('activity') == 'work_extra':
                amounts = [d['amount'] for who, d in step['effects']
                           if who == 8 and d['type'] == 'cash']
                hits.append((seq, tick, step['minutes'], amounts))
    require(hits == [(732, 44820, 240, [8830]), (752, 45614, 240, [8830])], 'two extra shifts')
    regular = [(w['seq'], w['net']) for w in data['wages']
               if w['person'] == 8 and w['at'].startswith('2019-02')]
    require(regular == [(800, 294459)], 'extra work is not a second monthly salary')


def corruption(original, guard):
    with tempfile.TemporaryDirectory(prefix='pay52-red-') as d:
        src = Path(d) / 'valid.db'
        data = execute(original, 'new', src, 43011, 24, 40)
        hits = [p for p in data['wages'] if p['person'] == 14]
        require([(x['seq'], x['net']) for x in hits] == [(694, 1301070), (806, 2082722)], '42')
        separate_work_extra(src, data)
        digest = data['digest']
        require(execute(guard, 'reopen', src)['digest'] == digest, 'legitimate pair rejected')
        red = []
        for name in ('repeat_payday', 'repeat_firm', 'missing_row', 'duplicate_row',
                     'wrong_employee', 'negative', 'duplicate_payday_next_minute',
                     'replace_second_with_first', 'firm_negative', 'payday_without_employer_change'):
            db = Path(d) / f'{name}.db'
            with closing(sqlite3.connect(src)) as left, closing(sqlite3.connect(db)) as right:
                left.backup(right)
                seq = 806 if 'payday' in name or name == 'negative' else 694
                tick, kind, subject, payload = right.execute(
                    'SELECT t,kind,subject,payload FROM events WHERE seq=?', (seq,)
                ).fetchone()
                if name.startswith('repeat') or name == 'duplicate_payday_next_minute':
                    tick += int(name.endswith('minute'))
                    right.execute('INSERT INTO events(t,kind,subject,payload) VALUES(?,?,?,?)',
                                  (tick, kind, subject, payload))
                else:
                    item = json.loads(payload)
                    if name == 'negative':
                        item['amount_minor'] = -1
                    elif name == 'firm_negative':
                        item['wages'][0][1] = -1
                    elif name == 'replace_second_with_first':
                        require(len(item['wages']) == 2, 'fixture')
                        item['wages'][1] = item['wages'][0]
                    elif name == 'payday_without_employer_change':
                        # Worker 22 remains on company 1's rolls on 5 February.
                        item['id'] = 22
                        right.execute('UPDATE events SET subject=22 WHERE seq=?', (seq,))
                    elif name == 'missing_row':
                        item['wages'].pop()
                    elif name == 'duplicate_row':
                        item['wages'].append(item['wages'][0])
                    else:
                        item['wages'][0][0] = 99999999
                    right.execute('UPDATE events SET payload=? WHERE seq=?', (json.dumps(item), seq))
                right.commit()
            stamp = fingerprint(db)
            before = execute(original, 'reopen', db)
            require('digest' in before and before['digest'] != digest, name + ': original')
            after = execute(guard, 'reopen', db)
            require('error' in after and any(x in after['error'] for x in ['выплаты', 'ведомости']),
                    name + ': wrong error ' + str(after))
            require(fingerprint(db) == stamp, name + ': modified history')
            red.append(name)
        return red


def series(a, b):
    for n, first in [(24, 52001), (120, 52101)]:
        for seed in range(first, first + 6):
            print('pair', seed, n, flush=True)
            yield compare(a, b, seed, n, split=seed == first)
