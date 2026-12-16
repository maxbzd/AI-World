"""Lost-response reproduction in a disposable R6 profile. No store/service payment."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from desktop import binary, desktop, journal, require, snapshot


def repeat(build, key, seed):
    origin = build / key
    with TemporaryDirectory() as t:
        folder = Path(t)
        with desktop(origin, folder) as app:
            wid = app.create(seed)
            before = snapshot(app, wid, seed, 0)
            copy = app(f'/app/api/worlds/{wid}/duplicate', dict(name='Повтор', reseed=False))['id']
            require(wid != copy, 'duplicate ID')
            app.reopen(copy)
            require(snapshot(app, copy, seed, 0) == before, 'clone drift')
            # This conventional R6 command has NO idempotency contract.
            op = dict(targets=[1], ops=[dict(op='add_cash', uah=-123.45)], note='Контроль 99')
            app('/api/god', op)  # committed; the simulated caller discards this reply
            once = snapshot(app, copy, seed, 0)
        with desktop(origin, folder) as app:
            app.reopen(copy)
            require(snapshot(app, copy, seed, 0) == once, 'lost commit')
            app('/api/god', op)
            twice = snapshot(app, copy, seed, 0)
            _, rows = journal(app.data / 'worlds' / copy)
            events = [r for r in rows if r[2] == 'god']
            require(all(json.loads(r[4])['targets'] == [1] for r in events), 'wrong subject')
            require(before['hero_minor'] - once['hero_minor'] == 12345, 'wrong first amount')
            delta = before['hero_minor'] - twice['hero_minor']
            require(len(events) in (1, 2) and delta == 12345 * len(events), 'amount/log')
            app.reopen(wid)
            require(snapshot(app, wid, seed, 0) == before, 'source changed')
        with desktop(origin, folder) as app:
            app.reopen(copy)
            require(snapshot(app, copy, seed, 0) == twice, 'repeat not durable')
        return dict(**binary(build, key), seed=seed, world_id=copy, original_id=wid,
                    target_ref=dict(kind='resident', id=1, world_id=copy), minute=0,
                    source_seq=[e[0] for e in events], before=before['hero_minor'],
                    after=once['hero_minor'], after_retry=twice['hero_minor'],
                    actual_debit_minor=delta, block_automatic_retry=len(events) != 1)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('build', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--seed', type=int, required=True)
    a = p.parse_args()
    records = [repeat(a.build, k, a.seed) for k in ('preview', 'social')]
    with a.output.open('x') as f:
        print(json.dumps(records, indent=2), file=f)
    for r in records:
        print(r['commit_sha'], r['source_seq'], r['actual_debit_minor'],
              'BLOCK automatic retry' if r['block_automatic_retry'] else 'no duplicate')
