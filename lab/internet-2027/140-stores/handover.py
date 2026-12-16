"""One edition, not just separate last-unit races; verify the number of physical handovers."""
import json
from tempfile import TemporaryDirectory
from desktop import desktop
from verify import PRICE, SITES, accounts, buy, edition, read, reopen, req, send


def count(g, actor, category):
    items = g.call(f'/api/resident/{actor}')['possessions']
    return sum(item['category'] == category for item in items)


def stock(g):
    item, = read(g)['offers']
    return [item['remaining'], item['available']]


def check(seed, sites):
    with TemporaryDirectory() as profile:
        with desktop(profile) as g:
            world = g.start(seed)
            seller, buyer, rival = g.owner, g.buyer, g.other
            before = g.state()
            e = edition(g, 'Комплект 04', units=4, auction=True)
            lot = send(g, req(g, seller, None, 'publish', edition=e))['lot_id']
            category = read(g)['offers'][0]['category']
            start = count(g, buyer, category)
            path = [stock(g)]
            send(g, req(g, rival, lot, 'bid', amount_minor=PRICE))
            path.append(stock(g))
            for n, site in enumerate(sites, 1):
                command = buy(g, buyer, lot, site)
                send(g, command)
                send(g, command, 'replayed')
                path.append(stock(g))
                assert count(g, buyer, category) == start + n
                assert accounts(before, g.state()) == [0, -PRICE*n, 0, 0, PRICE*n, 0]
            held = g.state()
            send(g, buy(g, buyer, lot, 'rozetka'), 'reserved')
            assert g.state() == held
        with desktop(profile) as g:
            reopen(g, world)
            assert g.state() == held and stock(g) == [1, 0]
            send(g, req(g, rival, lot, 'cancel_bid'))
            path.append(stock(g))
            last = buy(g, buyer, lot, 'rozetka')
            send(g, last)
            path.append(stock(g))
            assert path == [[4, 4], [4, 3], [3, 2], [2, 1], [1, 0], [1, 1], [0, 0]]
            paid = g.state()
            assert paid['head'] == before['head'] + 7
        with desktop(profile) as g:
            reopen(g, world)
            send(g, last, 'replayed')
            for site in ('rozetka', *sites):
                send(g, buy(g, rival, lot, site), 'sold_out')
            assert stock(g) == [0, 0] and g.state() == paid
            delta = accounts(before, paid)
            gain = count(g, buyer, category) - start
            assert gain == 4 and delta == [0, -4*PRICE, 0, 0, 4*PRICE, 0]
            print(json.dumps(dict(seed=seed, lot=lot, sites=[*sites,'rozetka'],
                                  remaining_free=path, category=category,
                                  received=gain, delta_minor=delta)), flush=True)


if __name__ == '__main__':
    for seed, sites in enumerate(SITES, 140301):
        check(seed, sites)
