"""Cross-check the staged invite path from the SQLite log, never a private save.
No private text is emitted. Mutations are in memory; the DB is read-only."""
import contextlib
import copy
import json
from pathlib import Path
import sqlite3
import sys


def check(records):
    seen, invited, declined, accepted, removed = {}, {}, {}, {}, {}
    uses, snoozed, mentions, messages = [], {}, [], {}
    for seq,at,event in records:
        r=event['record']
        if event['type']=='attention':
            i=r['intent']
            assert i['expected_revision']==seq-1 and i['expected_minute']==at
            c=i['command']
            if c['kind']=='use':
                assert c['activity']=='open' and c['duration_minutes']==1
                assert c['endpoint']=={'device':'phone','owner':3}
                assert c['app_id']==7 and i['actor']==3
                uses.append((seq,at,i['request_id']))
            continue
        assert event['type']=='boundary_v7' and r['event_id']==seq and r['at_minute']==at
        q=r['request']
        assert q['expected_revision']==seq-1 and r['app_id']==7
        who=r['principal']
        assert q['actor_account_id']==10000+who
        assert q['request_id'] not in seen
        seen[q['request_id']]=seq
        kind,target=q['kind'],q['target_id']
        if kind in {'invite','decline','accept','remove'}:
            assert target==700 and q['target_kind']=='group'
        if kind=='invite':
            assert who==1
            recipient=q['payload']['account_id']-10000
            assert recipient not in invited
            invited[recipient]=seq
        if kind=='decline': declined[who]=seq
        if kind=='accept': accepted[who]=seq
        if kind=='remove':
            assert who==1
            removed[q['payload']['account_id']-10000]=seq
        if kind=='snooze':
            assert who==3
            snoozed[target]=q['payload']['until_minute']
        if kind=='publish_group':
            assert who==1 and q['payload']['group_id']==700
            messages[target]=seq
        if kind=='mention':
            assert r['alert'] and q['payload']['account_id']==10003 and who==1
            mentions.append((seq,target))
    assert set(invited)=={2,3,4} and set(declined)=={2}
    assert set(accepted)=={3} and set(removed)=={3,4}
    assert len(uses)==len(mentions)==1
    (opened,when,request_id),=uses
    assert request_id==f"inbox:10003:{invited[3]}"
    assert when==435==snoozed[invited[3]]
    (mention,post),=mentions
    assert invited[2]<declined[2] and invited[4]<removed[4]<messages[post]
    assert invited[3]<opened<accepted[3]<messages[post]<mention<removed[3]
    return dict(open_seq=opened,t=when,person_minutes={'2':0,'3':1,'4':0},post=post,mention=mention,
                declined=declined,accepted=accepted,removed=removed)


def trace(path):
    uri=Path(path).resolve().as_uri()+'?mode=ro'
    with contextlib.closing(sqlite3.connect(uri,uri=True)) as db:
        rows=[(i,t,json.loads(p)) for i,t,p in db.execute(
            "SELECT seq,t,payload FROM events WHERE kind IN ('boundary_v7','attention') ORDER BY seq")]
    result=check(rows)
    for fault in ('recipient','time','access'):
        corrupt=copy.deepcopy(rows)
        for i,t,e in corrupt:
            r=e['record']
            if i==result['mention'] and fault=='recipient': r['request']['payload']['account_id']=10004
            if i==result['open_seq'] and fault=='time': r['intent']['expected_minute']+=1
            if i==result['mention'] and fault=='access': r['alert']=False
        try:
            check(corrupt)
        except AssertionError:
            continue
        raise AssertionError('Missed '+fault)
    print(json.dumps(dict(case=Path(path).name,mutations_rejected=3,**result)),flush=True)


if __name__=='__main__':
    if not __debug__ or not sys.argv[1:]:
        raise SystemExit('Use: python3 trace.py NEWLY_GENERATED_INVITE_DB [...]')
    for path in sys.argv[1:]:
        trace(path)
