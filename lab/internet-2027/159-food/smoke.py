"""Owner's real CLI. Run on a fresh *synthetic* studio copy, not a real save."""
import json
import pathlib
import sqlite3
import subprocess
import sys
import tempfile


def smoke(binary, fixture):
    with tempfile.TemporaryDirectory() as tmp:
        db = pathlib.Path(tmp) / 'lunch.db'
        with sqlite3.connect(fixture.as_uri() + '?mode=ro', uri=True) as source, sqlite3.connect(db) as copy:
            source.backup(copy)
        world = 'fictional-owner'
        args = [binary, '--db', db, '--world-id', world]

        def command(actor, verb, *extra, body=None, ok=True):
            r = subprocess.run([*args, '--actor', str(actor), '--god', verb, *extra],
                               input=json.dumps(body), capture_output=True, text=True)
            assert (r.returncode == 0) == ok, (actor, verb, r.stdout, r.stderr)
            return json.loads(r.stdout)

        def prepare(actor, kind, **action):
            state = command(actor, 'menu')
            return dict(world_id=world, actor=actor, request_id=f'food-{actor}-{state["revision"]}',
                        expected_seed=state["seed"], expected_revision=state['revision'], expected_minute=state['now_minute'],
                        action={'kind': kind, **action})

        def submit(actor, kind, **action):
            return command(actor, 'apply', body=prepare(actor, kind, **action))

        off = subprocess.run([*args, '--actor', '3', 'menu'], capture_output=True)
        assert off.returncode != 0 and not off.stdout
        lot = submit(1, 'stock', business=1, product=6, portions=1, price_minor=12345)['receipt']['lot']
        menu = command(3, 'menu')
        item = menu['menu'][0]
        initial = menu['cash_minor']
        order = submit(3, 'order', lot=lot, platform='wolt', method='delivery',
                       total_minor=item['delivery_minor'])['receipt']['order_id']
        command(3, 'advance', '2')

        def payment():
            row = command(3, 'menu')['orders'][0]
            return prepare(3, 'pay', order=order, total_minor=row['total_minor'],
                           ready_minute=row['ready_if_paid_now'])

        refusal = command(3, 'apply', body=payment(), ok=False)
        assert not refusal['accepted'] and 'Нет курьера' in refusal['reason']
        submit(3, 'pickup', order=order)
        command(3, 'advance', '1')
        q = payment()
        paid = command(3, 'apply', body=q)
        retry = command(3, 'apply', body=q)
        assert retry['reason'] == 'replayed' and retry['event_refs'] == paid['event_refs']
        command(3, 'apply', body=prepare(3, 'eat', order=order), ok=False)
        command(3, 'advance', str(paid['cost_minutes']))
        eat = submit(3, 'eat', order=order)
        end = command(3, 'menu')
        sales = command(1, 'menu')['stockable'][0]['sales_month']
        assert initial - end['cash_minor'] == paid['amount_minor'] == sales == 12345
        assert end['orders'][0]['state'] == 'eaten' and end['hunger'] == 0
        assert end['menu'][0]['stock'] == retry['amount_minor'] == eat['amount_minor'] == 0
        print(json.dumps(dict(world=world, lot=lot, order=order, failure=refusal['reason'],
                              paid=paid['event_refs'], received=eat['event_refs'],
                              sales=sales, receipt=paid['receipt'], hunger=[menu['hunger'], end['hunger']],
                              repeated_charge=retry['amount_minor']), ensure_ascii=False))


if __name__ == '__main__':
    smoke(sys.argv[1], pathlib.Path(sys.argv[2]).resolve(strict=True))
