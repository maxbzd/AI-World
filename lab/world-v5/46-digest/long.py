"""Exploratory test AFTER the frozen comparison: one busier year, no screenshots."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sqlite3
import subprocess as sp
import tempfile

from verify import BIN, audit, evidence, measure, serve


def check(seed):
    with tempfile.TemporaryDirectory() as temp:
        db = Path(temp).resolve() / 'long.db'
        sp.run([BIN / 'aiworld', 'new', '--db', db, '--residents', '96', '--seed', str(seed)],
               check=True, stdout=sp.DEVNULL)
        results = []
        for step in (90, 90, 90, 95):
            sp.run([BIN / 'aiworld', 'run', '--db', db, '--days', str(step), '--mind', 'mock'],
                   check=True, stdout=sp.DEVNULL)
            with serve(db) as url:
                news, news_ms = measure(url + 'api/news?limit=300&min=1')
                data, ms = measure(url + 'api/news/digest?days=30')
                result = audit(db, data, news, 30)
            with sqlite3.connect(db.as_uri() + '?mode=ro', uri=True) as sql:
                count = sql.execute('SELECT count(*) FROM events').fetchone()[0]
            cases = evidence(db, 30)[2]
            before = Counter(k for facts in cases.values() for _, k, _ in facts)
            selected = Counter(k for key in result['C'] for _, k, _ in cases[key])
            results.append({**result, 'date':data['end'], 'events':count, 'http_ms_A_C':[news_ms,ms],
                            'loss_available_selected':[before['loss'],selected['loss']],
                            'closures_available_selected':[before['closed'],selected['closed']]})
        return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--seed', type=int, choices=[46002, 46003], default=46002)
    args = parser.parse_args()
    print(json.dumps({'seed':args.seed, 'residents':96, 'quarter_checks':check(args.seed)}, indent=2))
