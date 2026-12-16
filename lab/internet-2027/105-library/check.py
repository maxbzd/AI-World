"""End-to-end: both executables, real R6 storage, no model or network."""
from desktop import desktop
import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import wave


class Library:
    def __init__(self, h, wid):
        self.h, self.wid = h, wid
        self.token, self.actor = None, None
        self.n = 0

    def api(self, op, *, expect=200, **fields):
        return self.h.api('/app/api/library', dict(op=op, world_id=self.wid, **fields),
                          expect=expect, token=self.token)

    def enter(self, actor):
        self.token = None
        r = self.api('enter', resident=actor, confirm_god=True)
        assert actor == r['actor']
        self.token, self.actor = r.pop('token'), actor
        return r

    def read(self):
        return self.api('shelf')

    def make(self, kind, **fields):
        self.n += 1
        view = self.read()
        return dict(world_id=self.wid, request_id=f'q{self.n}', actor=self.actor,
                    expected_minute=view['now_minute'], expected_revision=view['revision'],
                    action=dict(kind=kind, **fields))

    def apply(self, req, reason='applied'):
        before = self.read()
        result = self.api('command', request=req)
        assert result['reason'] == reason, (reason, result)
        assert result['amount_minor'] == result['cost_minutes'] == 0
        view = self.read()
        assert result['revision'] == view['revision']
        if reason == 'applied':
            assert result['accepted'] and result['event_refs'] == [before['revision']+1]
            assert result['revision'] == before['revision']+1
        else:
            assert result['accepted'] == (reason == 'replayed')
            assert before == view
        return result

    def act(self, kind, reason='applied', **fields):
        return self.apply(self.make(kind, **fields), reason)

    def media(self, target, rev=None):
        return self.api('media', target=target, revision=rev or self.read()['revision'])['file']

    def open(self, target):
        return self.api('open', target=target)['card']


def scenario(h, wid, seed):
    b = Library(h, wid)
    empty = b.read()
    assert not empty['documents'] and 'albums' not in empty and 'quota' not in empty
    a, other, third = [p['id'] for p in empty['people']][:3]
    before = h.api('/api/world')
    start = empty['revision']
    b.api('enter', resident=a, confirm_god=False, expect=403)
    b.api('shelf', actor=a, expect=422)
    assert b.enter(a)['quota']['used'] == 0
    secret = 'Hidden-' + str(seed)
    stamp = ('010021004500' * 8)[seed%7:] + ('010021004500' * 8)[:seed%7]
    art = dict(format='drawing',pixels=stamp)
    pic = dict(previous=None,title='A',note='B',permit='reuse',item=art)
    b.act('save', 'invalid', **dict(pic,item=dict(format='drawing',pixels='0'*96)))
    b.act('save', 'invalid', **dict(pic,item=dict(format='melody',notes='00000000')))
    b.act('save', 'unavailable', **dict(pic,item=dict(format='description',work_id=999)))
    intent = b.make('save', **pic)
    b.apply(dict(intent,actor=other), 'unavailable')
    b.apply(dict(intent,world_id='other'), 'unavailable')
    t = b.apply(intent)['result']
    assert b.apply(intent, 'replayed')['event_refs'] == [t['id']]
    b.apply(dict(intent,action=dict(intent['action'],title='collision')), 'conflict')
    b.apply(dict(intent,request_id='old'), 'stale')
    assert b.read()['quota']['used'] == 344 and t['version'] == 1
    first = b.media(t)
    assert first['mime']=='image/bmp' and bytes(first['bytes'])[:2]==b'BM'
    assert len(first['bytes']) == 342
    private = b.act('save', **dict(pic,title=secret,permit='private'))['result']
    duplicate_cost = b.read()['quota']['used'] - 344
    assert duplicate_cost == len(secret)+1 and b.media(private)==first
    version = b.act('save', **dict(pic,previous=t,title='revision',
                         item=dict(format='description'),note='No audio here'))['result']
    assert version['version']==2 and version['id']==t['id']
    assert b.media(version) is None and b.media(t)==first
    assert b.open(t)['title']=='A' and b.open(version)['title']=='revision'
    assert b.open(dict(t,world_id='other')) is None
    b.act('save','stale',**dict(pic,previous=t))
    song = dict(pic,item=dict(format='melody',notes='12345123'),permit='view')
    track = b.act('save',**song)['result']
    wav=b.media(track)
    assert wav['mime']=='audio/wav'
    with wave.open(io.BytesIO(bytes(wav['bytes']))) as f:
        assert (f.getframerate(),f.getnframes())==(8000,8000)
    used = b.read()['quota']['used']
    b.act('save','full',**dict(song,item=dict(format='melody',notes='12345124')))
    shared = b.act('album', title='Joint')['event_refs'][0]
    b.act('editor', album=shared,resident=other)
    old = b.token
    view=b.enter(other)
    assert secret not in json.dumps(view) and not view['albums'][0]['cover']
    h.api('/app/api/library', {'op':'shelf','world_id':wid},403,token=old)
    assert b.open(private) is None and b.media(private) is None
    b.act('access','unavailable',target=private,permit='reuse')
    b.act('pin','unavailable',album=shared,target=private)
    b.act('pin','unavailable',album=shared,target=track)
    b.act('pin',album=shared,target=t)
    b.act('cover',album=shared,target=t)
    b.act('pin','conflict',album=shared,target=t)
    b.act('cover','unavailable',album=shared,target=version)
    own=b.act('album',title='Solo')['event_refs'][0]
    b.act('transfer','unavailable',album=shared,to=999,target=t)
    assert b.read()['albums'][0]['cover']==t
    b.act('transfer',album=shared,to=own,target=t)
    boards = b.read()['albums']
    assert not boards[0]['items'] and boards[0]['cover'] is None
    assert boards[1]['items'][0]['target']==t and b.read()['quota']['used']==0
    b.act('pin',album=shared,target=t)
    b.act('cover',album=shared,target=t)
    assert b.enter(third)['albums']==[]
    b.act('pin','unavailable',album=shared,target=t)
    assert b.enter(a)['albums'][0]['cover']==t
    b.act('editor',album=shared,resident=None)
    assert [row['id'] for row in b.enter(other)['albums']]==[own]
    b.act('transfer','unavailable',album=own,to=shared,target=t)
    b.enter(a)
    b.act('editor',album=shared,resident=other)
    stale=b.read()['revision']
    unpub=b.act('withdraw',target=version)
    assert b.read()['quota']['used']==used
    # Revocation must remove old article, preview and hidden count, including
    # the copy in the former editor's personal board.
    view=b.enter(other)
    assert [c['target'] for c in view['documents']]==[track]
    assert all(not board['items'] and board['cover'] is None for board in view['albums'])
    for target in (private,t,version):
        assert b.open(target) is None and b.media(target) is None
    assert b.media(t,stale) is None
    b.act('remove','unavailable',album=own,target=t)
    public=h.api('/api/events?after='+str(start))
    rows=public['events']
    assert rows and len(rows)==view['revision']-start
    assert all(r['subject'] is None and r['kind']=='library' and
               r['payload']=={'type':'library'} for r in rows)
    assert secret not in json.dumps(public)
    state=h.api('/api/world')
    assert before['digest']!=state['digest']
    for key in ['residents','now_minutes','businesses','posts']:
        assert state[key]==before[key]
    with contextlib.closing(sqlite3.connect(f'file:{h.db(wid)}?mode=ro',uri=True)) as c:
        data=c.execute("select seq,payload from events where kind='library' order by seq").fetchall()
    records=[json.loads(p)['record'] for _,p in data]
    files=[f['file'] for f in records if f['file'] is not None]
    assert files==[first,wav]
    # Normalize ONLY the dynamic world identity for cross-profile comparisons.
    trace=hashlib.sha256(json.dumps(data).replace(wid,'WORLD').encode()).hexdigest()
    return dict(actors=[a,other,third],start=start,first=t['id'],withdraw=unpub['event_refs'][0],
                events=len(rows),used=used,stored_bytes=sum(len(f['bytes']) for f in files),
                duplicate_increment=duplicate_cost,trace=trace), (view,intent,t,first,private)


def run(base,candidate,seed):
    result={'seed':seed}
    with tempfile.TemporaryDirectory() as temp:
        d=Path(temp)
        with desktop(base,d/'base',False) as h:
            wid=h.make(seed)
            h.api('/app/api/library',{'op':'shelf','world_id':wid},404)
            before=h.api('/api/world')
            h.api('/app/api/world/close',{})
            for profile in ['off','on','repeat']:
                shutil.copytree(d/'base',d/profile)
            h.api(f'/app/api/worlds/{wid}/open',{})
            result['base']=h.run(wid)
        for profile in ['off','on','repeat']:
            path=d/profile
            with desktop(candidate,path,profile!='off') as h:
                h.api(f'/app/api/worlds/{wid}/open',{})
                assert before==h.api('/api/world')
                if profile=='off':
                    h.api('/app/api/library',{'op':'shelf','world_id':wid},404)
                    result['off']=h.run(wid)
                    continue
                log, payload=scenario(h,wid,seed)
                if profile=='on':
                    result['trace']=log
                else:
                    assert log==result['trace']
                # Abrupt process exit, not a polite save operation.
            with desktop(candidate,path,True) as h:
                h.api(f'/app/api/worlds/{wid}/open',{})
                b=Library(h,wid)
                view, original, t, file, private=payload
                assert b.enter(view['actor'])==view
                assert b.open(t) is None and b.media(private) is None
                b.enter(original['actor'])
                b.apply(original,'replayed')
                assert b.media(t)==file and b.media(private)==file
                duplicate=h.api(f'/app/api/worlds/{wid}/duplicate',{'name':'Copy'})['id']
                h.api(f'/app/api/worlds/{duplicate}/open',{})
                b.api('shelf',expect=409)
                copy=Library(h,duplicate)
                copy.enter(original['actor'])
                assert copy.open(t) is None and copy.media(t) is None
                assert copy.media(dict(t,world_id=duplicate))==file
                copy.apply(original,'unavailable')
                h.api(f'/app/api/worlds/{wid}/open',{})
                b.api('shelf',expect=403)
                result[profile]=h.run(wid)
            with desktop(candidate,path,False) as h:
                h.api(f'/app/api/worlds/{wid}/open',{})
                h.api('/app/api/library',{'op':'shelf','world_id':wid},404)
                assert h.api('/api/world')['now_minutes']==before['now_minutes']+7*1440
                h.api('/app/api/world/close',{})
                db=h.db(wid)
            # Corrupt only the disposable profile; no fallback to a different
            # image, no silent metadata loss on the next open.
            with contextlib.closing(sqlite3.connect(db)) as c:
                c.execute("update events set payload=json_set(payload,'$.record.file.bytes[0]',0) where seq=?",(t['id'],))
                c.commit()
            with desktop(candidate,path,True) as h:
                h.api(f'/app/api/worlds/{wid}/open',{},400)
                assert h.api('/app/api/state')['world'] is None
        assert len({result[k]['sha256'] for k in ('base','off','on','repeat')})==1
    print(json.dumps(result),flush=True)


if __name__=='__main__':
    for code in sys.argv[3:]:
        run(sys.argv[1],sys.argv[2],int(code))
