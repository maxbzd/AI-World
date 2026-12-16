"""Counterexamples on real R6 profiles, including same-label shops and a fork."""
from tempfile import TemporaryDirectory
import json
from desktop import desktop
from verify import PRICE, accounts, buy, edition, read, reopen, req, send


def probe(seed):
    with TemporaryDirectory() as profile, desktop(profile) as g:
        world = g.start(seed)
        first = edition(g, 'Тираж 04')
        p = send(g, req(g,g.owner,None,'publish',edition=first))['lot_id']
        other = read(g,g.other)['products']
        assert other and other[0]['business_id']!=first['business_id']
        second = dict(first,business_id=other[0]['business_id'],product_id=other[0]['product_id'])
        send(g,req(g,g.other,None,'publish',edition=second),'unavailable')  # no Etsy for retail
        second['handmade']=False
        q=send(g,req(g,g.other,None,'publish',edition=second))['lot_id']
        a,b=read(g)['offers']
        assert a['business']==b['business'] and a['business_id']!=b['business_id']
        assert 'etsy' in a['channels'] and 'etsy' not in b['channels']
        send(g,buy(g,g.buyer,q,'etsy'),'unavailable')
        before=g.state()
        send(g,buy(g,g.buyer,q,'amazon'))
        assert accounts(before,g.state())==[0,-PRICE,0,0,0,PRICE]
        assert [row['available'] for row in read(g)['offers']]==[1,0]
        stale=buy(g,g.buyer,p,'amazon')
        g.call('/api/god',dict(targets=[g.buyer],ops=[dict(op='move_city',city='warsaw',district='centrum')]))
        send(g,stale,'stale')
        send(g,buy(g,g.buyer,p,'rozetka'),'not_local')
        g.call('/api/god',dict(targets=[g.owner],ops=[dict(op='rename',name='Новое имя')]))
        assert read(g)['offers'][0]['lot_id']==p
        live=g.state()
        copy=g.call(f'/app/api/worlds/{world}/duplicate',dict(name='Копия'))['id']
        reopen(g,copy)
        assert g.state()==live
        g.call('/api/stores?world_id='+world,status=409)
        g.call('/api/stores?world_id='+copy,status=409)
        g.call('/api/stores',stale,g.buyer,status=409)
        send(g,dict(stale,world_id=copy),'unavailable')
        assert g.state()==live
        reopen(g,world)
        assert g.state()==live
        send(g,req(g,g.owner,p,'withdraw'))
        assert [x['lot_id'] for x in read(g)['offers']]==[q]
        send(g,buy(g,g.buyer,p,'amazon'),'unavailable')
        print(json.dumps(dict(seed=seed,lots=[p,q],retail_etsy=False,delta_minor=[0,-PRICE,0,0,0,PRICE],
                              moved_pickup=False,copy='blocked',original='intact',withdrawn=p)))


if __name__=='__main__':
    probe(140001)
