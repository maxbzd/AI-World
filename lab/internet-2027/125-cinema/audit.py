"""Independent, deliberately narrow verifier of the deterministic #125 route.

No engine or owner.py imports. A successful check is not monthly acceptance.
"""
import copy
import json
import sys


def verify(row):
    assert row['copies_match'] and row['route_repeat']
    a, b, v = row['author'], row['twin'], row['viewer']
    assert len({a,b,v}) == 3
    works = {}
    windows = {}
    receipts = set()
    address, history, completed, paid, open_sessions = {}, {}, set(), set(), {}
    activities = 0
    money = 0
    last = row['baseline_events']
    labels = []
    for e in row['trace']:
        m, cmd, seq, who = e['t'], e['input'], e['seq'], e['actor']
        assert seq > last and e['request_id'] not in receipts and e['kind']==cmd['kind']
        receipts.add(e['request_id'])
        last=seq
        link=e['link']
        title=link['title_id']
        location=(title,link['service'])
        award=0
        slot=0
        finish=False
        kind=e['kind']
        labels.append(kind)
        if kind=='release':
            assert who in (a,b) and title==seq and link['license_seq']==seq
            assert cmd['minutes']==30 and cmd['service']==link['service']
            assert cmd['chapter']['episode']==cmd['chapter']['season']==1
            assert all(old[:2]!=(who,cmd['work_id']) for old in works.values())
            works[title]=(who,cmd['work_id'],cmd['minutes'])
            windows[location]=(seq,cmd['window'])
        assert title in works
        author,work,duration=works[title]
        assert (e['author'],e['work_id'])==(author,work)
        source=(v,author,work)
        if kind=='license':
            assert who==author and cmd['title_id']==title and cmd['service']==link['service']
            assert cmd['previous']==windows.get(location,(None,None))[0] and link['license_seq']==seq
            windows[location]=(seq,cmd['window'])
        assert location in windows
        permit,rights=windows[location]
        assert permit==link['license_seq']
        if kind in ('start','confirm','review'):
            assert who==v and rights['premiere']<=m<rights['until']
            if kind=='start':
                slot=cmd['minutes']
                assert 0<slot<=duration-history.get(source,0)
                assert cmd['link']==link and source not in completed
                assert cmd['quoted_minor']==rights['price_minor'] and not open_sessions
                open_sessions[seq]=(link,m+slot,slot)
            elif kind=='confirm':
                start=cmd['start_seq']
                assert start in open_sessions
                anchor,deadline,length=open_sessions.pop(start)
                assert anchor==link and m>=deadline
                history[source]=history.get(source,0)+length
                address[(v,permit)]=address.get((v,permit),0)+length
                finish=history[source]==duration
                if finish:
                    assert source not in paid and source not in completed
                    completed.add(source)
                    award=rights['price_minor']
                    if award:
                        paid.add(source)
            else:
                assert source in completed and cmd['link']==link
                assert cmd['stars'] in range(1,6)
        assert e['position']==history.get((who,author,work),0)
        assert (e['amount_minor'],e['cost_minutes'],e['completed'])==(award,slot,finish)
        money+=award
        activities+=slot
    assert labels==['release','release','license','start','confirm','license','start','confirm','review']
    assert not open_sessions and paid=={(v,a,1)} and money==123 and activities==30
    assert row['week_at']==row['trace'][0]['t']+7*1440+15
    assert all(x in row['rejections'] for x in ('expired','license changed','before premiere'))
    assert row['own_minutes'].get('model_royalties',0)==0
    assert [y-x for x,y in zip(row['wallet_before'],row['wallet_after'],strict=True)]==[-money,money,0]
    assert max(address.values())==15 and history[(v,a,1)]==30
    return dict(seed=row['seed'], alias_minutes=max(address.values()), source_minutes=history[(v,a,1)],
                paid_minor=money, signed_rejections=len(row['rejections']))


def corrupted(r):
    for index,key,value in [(4,'amount_minor',125),(4,'completed',True),(7,'author',r['twin']),
                            (7,'position',15),(7,'t',r['trace'][6]['t']),(6,'cost_minutes',0),
                            (8,'request_id',r['trace'][0]['request_id'])]:
        bad=copy.deepcopy(r)
        bad['trace'][index][key]=value
        yield bad
    bad=copy.deepcopy(r)
    bad['trace'][5]['input']['window']['until']=r['trace'][7]['t']
    yield bad
    bad=copy.deepcopy(r)
    bad['own_minutes']['model_royalties']=123
    yield bad
    bad=copy.deepcopy(r)
    bad['wallet_after'][1]+=1
    yield bad
    bad=copy.deepcopy(r)
    bad['trace'].append(copy.deepcopy(r['trace'][7]))
    yield bad


if __name__=='__main__':
    assert not sys.flags.optimize
    entries=[json.loads(s) for s in sys.stdin if s.strip()]
    assert entries and len({r['seed'] for r in entries})==len(entries)
    for entry in entries:
        result=verify(entry)
        refused=0
        for bad in corrupted(entry):
            try:
                verify(bad)
            except AssertionError:
                refused+=1
            else:
                raise AssertionError('the verifier accepted a corrupted route')
        assert refused==11
        result['rejected_mutations']=refused
        print(json.dumps(result))
