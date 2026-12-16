"""Paid R6 handover, limited stock, timed auction and restart via the real Desktop API."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from itertools import permutations
import json
import os
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from desktop import desktop

PRICE = 12345
SITES = list(permutations(('workshop', 'amazon', 'etsy')))


def read(g, actor=None):
    if actor is None:
        data = g.call('/api/stores?world_id='+g.world)
        assert not data['products'] and all('controls' not in x for x in data['offers'])
        assert 'actor' not in json.dumps(data) and 'request_id' not in json.dumps(data)
        return data
    return g.call('/api/stores/desk', dict(world_id=g.world), actor)


def edition(g, variant, units=1, auction=False):
    src = read(g, g.owner)['products'][0]
    assert src['workshop']
    return dict(business_id=src['business_id'], product_id=src['product_id'],
                variant=variant, price_minor=PRICE, units=units,
                handmade=True, bid_end=1440 if auction else None)


def req(g, who, target, kind, **kw):
    snap = read(g)
    return dict(actor=who, target=target, world_id=g.world,
                expected_revision=snap['revision'], expected_minute=snap['now_minute'],
                request_id=f"{who}.{snap['revision']}", action=dict(kind=kind, **kw))


def send(g, r, reason='applied'):
    result = g.call('/api/stores', r, r['actor'])
    assert result['reason'] == reason, (r, result, reason)
    assert result['accepted'] == (reason in ('applied', 'replayed'))
    assert result['cost_minutes'] == 0
    if result['accepted']:
        assert result['event_refs'] == [r['expected_revision']+1]
    else:
        assert result['amount_minor'] == 0 and not result['event_refs']
    return result


def buy(g, actor, lot, site, price=PRICE):
    return req(g, actor, lot, 'buy', service_key=site, price_minor=price)


def reopen(g, world):
    g.world = world
    assert g.call(f'/app/api/worlds/{world}/open', {})['ok']


def accounts(a, b):
    return [y-x for x, y in zip(a['buyers']+a['tills'], b['buyers']+b['tills'])]


def size(profile):
    db, = profile.rglob('world.db')
    with sqlite3.connect(db) as c:
        n, length = c.execute("SELECT count(*), coalesce(sum(length(cast(payload as blob))),0) "
                              "FROM events WHERE kind='stores'").fetchone()
    return n, length


def control(profile, world, enabled, before):
    with desktop(profile, enabled=enabled) as g:
        reopen(g, world)
        assert g.state() == before
        if enabled:
            assert read(g)['offers'] == []
        else:
            g.call('/api/stores?world_id='+world, status=404)
        assert g.state() == before
        elapsed = g.step()
        return dict(state=g.state(), ms=elapsed, peak_kib=g.rss())


def intervention(profile, world, before, order, roles):
    owner, buyer, rival, poor = roles
    with desktop(profile) as g:
        reopen(g, world)
        g.owner = owner
        assert g.state() == before
        first = req(g, owner, None, 'publish', edition=edition(g, 'Синий'))
        g.call('/api/stores', first, status=403)
        g.call('/api/stores', dict(first, world_id='wrong'), owner, status=409)
        assert not g.call('/api/stores', first, buyer)['accepted']
        g.call('/api/stores', dict(first, charge=True), owner, status=422)
        assert g.state() == before
        lot = send(g, first)['lot_id']
        assert set(read(g)['offers'][0]['channels']) == {'workshop','amazon','etsy','rozetka'}
        block = g.state()
        send(g, buy(g, buyer, lot, 'amazon', PRICE-1), 'price_changed')
        send(g, buy(g, poor, lot, 'amazon'), 'insufficient')
        send(g, buy(g, owner, lot, 'workshop'), 'own_shop')
        assert g.state() == block
        requests = [buy(g, customer, lot, channel)
                    for customer,channel in zip((buyer, rival, poor), order)]
        receipt = send(g,requests[0])
        assert receipt['amount_minor'] == PRICE
        send(g, requests[1], 'stale')
        send(g, requests[2], 'stale')
        for channel in order:
            send(g,buy(g, rival, lot, channel), 'sold_out')
        for _ in range(10):
            send(g,requests[0],'replayed')
        paid = g.state()
        assert accounts(before,paid) == [0,-PRICE,0,0,PRICE,0]
        assert paid['head'] == before['head']+2
        assert read(g)['offers'][0]['available'] == 0
        possessions = g.call('/api/resident/'+str(buyer))['possessions']
        assert any(x['category']==read(g)['offers'][0]['category'] for x in possessions)
        second = send(g,req(g,owner,None,'publish',edition=edition(g,'Дуб',auction=True)))['lot_id']
        bid = req(g,rival,second,'bid',amount_minor=PRICE+345)
        send(g,bid)
        assert read(g)['offers'][1]['available'] == 0
        for channel in order:
            send(g,buy(g,buyer,second,channel),'reserved')
        send(g,buy(g,rival,second,'ebay',PRICE+345),'no_award')
        assert accounts(paid,g.state()) == [0]*6
        active = g.state()
    with desktop(profile) as g:
        reopen(g,world)
        assert g.state() == active
        assert read(g)['offers'][1]['auction']['state'] == 'open'
        send(g, requests[0], 'replayed')
        send(g, bid, 'replayed')
        assert g.state() == active
        elapsed = g.step()
        assert read(g)['offers'][1]['auction']['state'] == 'awarded'
        send(g,req(g,buyer,second,'bid',amount_minor=PRICE+346),'auction_closed')
        send(g,buy(g,buyer,second,'ebay',PRICE+345),'no_award')
        won = g.state()
        assert won['minute'] == 1440
        claim = buy(g,rival,second,'ebay',PRICE+345)
        seq = send(g,claim)['event_refs'][0]
        after = g.state()
        assert accounts(won,after) == [0,0,-PRICE-345,0,PRICE+345,0]
        assert read(g)['offers'][1]['auction']['state']=='claimed'
        send(g,buy(g,rival,second,'ebay',PRICE+345),'sold_out')
        events = [e for e in g.call('/api/events')['events'] if e['kind']=='stores']
        assert len(events)==5
        assert all(e['subject'] is None and e['payload']=={'type':'stores'} for e in events)
        assert after == g.state()
        rss=g.rss()
    with desktop(profile,enabled=False) as g:
        reopen(g,world)
        g.call('/api/stores?world_id='+world, status=404)
        assert g.state() == after
    with desktop(profile) as g:
        reopen(g,world)
        send(g,claim,'replayed')
        assert g.state() == after
    n, length = size(profile)
    assert n==5
    return dict(order=order, lot=lot, sale=receipt['event_refs'][0], auction=second,
                bid=bid['expected_revision']+1, claim=seq, buyer=buyer, winner=rival,
                before=before, paid=paid, pre_claim=won, after=after, ms=elapsed, peak_kib=rss,
                stored_bytes=length, events=n)



def run(seed):
    with TemporaryDirectory() as root:
        src=Path(root)/'base'
        with desktop(src, enabled=False, binary=os.environ['BASE_BINARY']) as g:
            world=g.start(seed)
            roles=(g.owner,g.buyer,g.other,g.poor)
            before=g.state()
        def fresh(label):
            return shutil.copytree(src,Path(root)/label)
        off=control(fresh('off'),world,False,before)
        on=control(fresh('on'),world,True,before)
        assert off['state']==on['state']
        order=SITES[(seed-1)%100%6]
        data=intervention(fresh('B'),world,before,order,roles)
        repeat=intervention(fresh('R'),world,before,order,roles)
        for key in set(data)-{'ms','peak_kib'}:
            assert data[key]==repeat[key], (key,data[key],repeat[key])
        return dict(seed=seed,world_id=world,off=off,observer=on,changed=data,
                    repeat=repeat['after']['digest'],repeat_ms=repeat['ms'])


def race():
    counts=[]
    with TemporaryDirectory() as profile, desktop(profile) as g:
        g.start(140010)
        for i in range(12):
            lot=send(g,req(g,g.owner,None,'publish',edition=edition(g,f'Гонка {i}')))['lot_id']
            before=g.state()
            rows=[buy(g,who,lot,via) for via,who in zip(SITES[i%6],(g.buyer,g.other,g.buyer))]
            for ix, row in enumerate(rows):
                row['request_id']+=f'.{ix}'
            with ThreadPoolExecutor(max_workers=3) as pool:
                out=list(pool.map(lambda r:g.call('/api/stores',r,r['actor']),rows))
            assert sorted(o['reason'] for o in out)==['applied','stale','stale']
            after=g.state()
            delta=accounts(before,after)
            assert delta[-2:]==[PRICE,0] and sum(delta)==0 and sum(n<0 for n in delta)==1
            counts.append(next(r['action']['service_key'] for r,o in zip(rows,out) if o['accepted']))
        print(json.dumps(dict(seed=140010,concurrent_requests=36,winners=counts,extra_sales=0)))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--start',type=int,default=140001)
    p.add_argument('--count',type=int,default=3)
    p.add_argument('--race',action='store_true')
    a=p.parse_args()
    if a.race:
        race()
    else:
        assert a.count > 0
        for seed in range(a.start,a.start+a.count):
            print(json.dumps(run(seed)),flush=True)
