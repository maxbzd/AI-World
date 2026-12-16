"""Check the generated 30-day stress case against its SQLite journal.

Only public aggregates and IDs for this one synthetic case leave the checker.
The in-engine assertions in combined.rs exercise current authorization.
"""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys


def verify(path):
    uri=Path(path).resolve().as_uri()+'?mode=ro'
    with closing(sqlite3.connect(uri,uri=True)) as db:
        assert db.execute('PRAGMA quick_check').fetchall()==[('ok',)]
        assert db.execute("SELECT count(*) FROM events WHERE kind='attention'").fetchone()==(0,)
        records=db.execute("SELECT seq,t,payload FROM events WHERE kind='boundary_v7' ORDER BY seq")
        counts={}
        mentions={}
        group=set()
        invited=set()
        state=[]
        removed=[]
        world=None
        post=None
        for seq,t,raw in records:
            ev=json.loads(raw)
            r=ev['record']
            q=r['request']
            if world is None: world=q['world_id']
            assert ev['type']=='boundary_v7' and q['world_id']==world
            assert r['app_id']==7 and r['at_minute']==t and r['event_id']==seq
            assert q['expected_revision']==seq-1 and q['request_id']==f'in:{seq-1}'
            who=r['principal']
            assert q['actor_account_id']==10000+who
            kind,details=q['kind'],q['payload']
            counts[kind]=counts.get(kind,0)+1
            if kind in ('create_group','invite','accept','remove'):
                assert q['target_kind']=='group' and q['target_id']==700
            if kind=='create_group':
                assert who==1
                group.add(who)
            if kind=='invite':
                assert who==1
                invited.add(details['account_id']-10000)
            if kind=='accept':
                assert who in invited
                group.add(who)
            if kind=='notifications':
                assert who==1 and q['target_id']==10001
                state.append((seq,t,details['enabled']))
            if kind=='publish_group':
                assert details['group_id']==700 and who==1
                post=q['target_id']
            if kind=='mention':
                assert who in group and who!=1 and who not in mentions
                assert r['alert'] and details['account_id']==10001 and q['target_id']==post
                assert state[-1][2] and t==0
                mentions[who]=seq
            if kind=='remove':
                assert who==1
                removed.append((seq,t,details['account_id']-10000))
        assert counts==dict(create_group=1,invite=1000,accept=1000,notifications=2,
                            publish_group=1,mention=1000,remove=1)
        assert group==set(range(1,1002)) and invited==set(mentions)==group-{1}
        assert len(state)==2 and state[0][1:]==(0,True) and state[1][1:]==(43200,False)
        assert len(removed)==1 and removed[0][1:]==(43200,2)
        first,last=min(mentions.values()),max(mentions.values())
        assert state[0][0]<first and last-first==999 and last<removed[0][0]<state[1][0]
        print(json.dumps(dict(world=world,first=first,last=last,distinct_actors=len(mentions),
                              post=post,attention=0,remove_seq=removed[0][0],disabled=state[1][0],
                              minute=state[1][1],counts=counts)))


if __name__=='__main__':
    if not __debug__ or len(sys.argv)!=2:
        raise SystemExit('Use: python3 storm.py NEWLY_GENERATED_STORM_DB')
    verify(sys.argv[1])
