"""Compare identical R6 journals (stock / stock / OFF / explicit center)
and a separate process reopening the first stock data directory."""
import contextlib
import json
from pathlib import Path
import resource
import sqlite3
import statistics
import sys
import tempfile
import time
from urllib.error import HTTPError
from inspect_world import desktop, run, request, summary


@contextlib.contextmanager
def query(db):
    with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as conn:
        yield conn


def compare(left,right):
    with query(left) as a,query(right) as b:
        sql='SELECT seq,t,kind,subject,payload FROM events ORDER BY seq'
        rows=0
        for x,y in zip(a.execute(sql),b.execute(sql),strict=True):
            assert x==y, ('mismatch',x[0])
            rows+=1
        assert rows>=1000
        return rows


def wallet(w):
    return [(r['id'],r['cash_uah']) for r in w['residents']]


def rejected(url,code,req):
    try:
        request(url,'/api/inbox',**req)
    except HTTPError as e:
        assert e.code==code,(e.code,code)
        assert b'PRIVATE-' not in e.read()
    else:
        raise AssertionError(('Unexpected success',req))


def ledger(db,now):
    # A committed action can be dated after the simulation cursor. Never
    # substitute count equality for checking every ticket of the current set.
    ids={}
    with query(db) as conn:
        for seq,t,payload in conn.execute(
                "SELECT seq,t,payload FROM events WHERE kind='action_resolved' ORDER BY seq"):
            for a in json.loads(payload)['actions']:
                for who,e in a.get('effects',[]):
                    if e['type']=='post':
                        assert t>=0 and e['id'] not in ids
                        ids[e['id']]=(who,e['topic'],t,seq)
    assert now==30*1440 and 0<len(ids)<=400
    visible={i:r[:3] for i,r in ids.items() if r[2]<=now}
    future={i:r[2:] for i,r in ids.items() if r[2]>now}
    return visible,future


def probe(url,w,visible,future):
    params={k:w[k] for k in ('world_id','digest','now_minutes')}
    params.update(start=1380,end=420)
    rejected(url,409,dict(params,world_id='missing'))
    rejected(url,409,dict(params,now_minutes=w['now_minutes']+1))
    rejected(url,409,dict(params,digest='0'*16))
    rejected(url,409,dict(params,source=999999))
    rejected(url,422,dict(params,viewer='resident',account_id=11))
    rejected(url,400,dict(params,start=1440))
    for ticket in future:
        for verify in (False,True):
            rejected(url,409,dict(params,source=ticket,verify=verify))
    stats=[]
    for i in range(6):
        t=time.perf_counter()
        got=request(url,'/api/inbox',**params)
        stats.append((time.perf_counter()-t)*1000)
        if i:
            assert data==got
        data=got
    assert data['quiet'] and not data['limited']
    assert '"text":' not in json.dumps(data)
    groups=data['groups']
    assert groups and not any(g['key']['topic']['kind']!='public' for g in groups)
    assert len(groups)==len({(g['key']['topic']['id'],g['key']['author']) for g in groups})
    refs=[(s,g) for g in groups for s in g['sources']]
    assert len({r['ticket'] for r,_ in refs})==len(refs)
    assert len(refs)>0
    actual={r['ticket']:(g['key']['author'],g['key']['topic']['id'],r['at']) for r,g in refs}
    assert actual==visible,(actual.keys()^visible.keys(),len(visible))
    assert len(groups)==len({row[:2] for row in visible.values()})
    for g in groups: assert g['count']==len(g['sources'])
    for r,g in [refs[0],refs[-1]]:
        opened=request(url,'/api/inbox',**params,source=r['ticket'])['post']
        assert opened['id']==r['ticket'] and opened['author']==g['key']['author']
        assert opened['topic']==g['key']['topic']['id'] and opened['text']
        proof=request(url,'/api/inbox',**params,source=r['ticket'],verify=True)
        assert 'post' not in proof and 'groups' not in proof
    after=request(url,'/api/world')
    assert w['digest']==after['digest'] and w['now_minutes']==after['now_minutes']
    assert wallet(w)==wallet(after)
    return dict(groups=len(groups),accessed=len(refs),first=refs[0][0]['ticket'],
                p50_ms=round(statistics.median(stats[1:]),2),denials=6+2*len(future),
                response_bytes=len(json.dumps(data,ensure_ascii=False).encode()))


def batch(stock,binary,seed,temp):
    results=[]
    for i,exe in enumerate([stock,stock,binary,binary]):
        d=temp/str(i);d.mkdir()
        with desktop(exe,d) as url:
            w,elapsed=run(url,seed)
            db=next(d.rglob('world.db'))
            base=summary(db)
            if i==0:
                control=db
                expected=w
                shape=base
            if i==2: trial_id=w['world_id']
            if i==3:
                visible,future=ledger(control,expected['now_minutes'])
                if seed==12217:
                    assert future=={64:(43248,1513)}
                check=probe(url,w,visible,future)
                assert check['accessed']+len(future)==shape['posts']
                assert check['groups']==len(set(r[:2] for r in visible.values()))
                if not future:
                    assert check['groups']==shape['pairs']
            assert w['digest']==expected['digest'] and wallet(w)==wallet(expected)
            assert base==shape
        same=compare(control,db)
        results.append(elapsed)
    with desktop(binary,temp/'0') as url:
        request(url,"/app/api/worlds/"+expected['world_id']+"/open",_post=True)
        old=request(url,'/api/world')
        assert old['digest']==expected['digest']
        restored=probe(url,old,visible,future)
        assert check['first']==restored['first']
    compare(control,db)
    raw=sorted({p['id'] for p in expected['posts']} & future.keys())
    assert raw==sorted({p['id'] for p in w['posts']} & future.keys())
    unlocked=[]
    if future:
        # Do not advance either copy used for the equivalence checks.
        with desktop(binary,temp/'2') as url:
            request(url,"/app/api/worlds/"+trial_id+"/open",_post=True)
            request(url,"/api/run",days=1)
            now=request(url,"/api/world")
            params={k:now[k] for k in ('world_id','digest','now_minutes')}
            for ticket,(at,seq) in future.items():
                assert now['now_minutes']>=at
                item=request(url,'/api/inbox',**params,start=0,end=0,source=ticket)['post']
                assert item['id']==ticket and item['text']
                unlocked.append(ticket)
    print(json.dumps(dict(seed=seed,world=expected['world_id'],digest=w['digest'],
        times=results,checked_rows=same,**base,**check,legacy=True,
        future=future,unlocked=unlocked,raw_snapshot_future=raw,
        visible_authors=len({r[0] for r in visible.values()}),
        max_child_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)),flush=True)


if __name__=='__main__':
    assert __debug__
    assert len(sys.argv)>=4
    for seed in map(int,sys.argv[3:]):
        with tempfile.TemporaryDirectory() as temporary:
            batch(sys.argv[1],sys.argv[2],seed,Path(temporary))
