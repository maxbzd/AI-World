"""Copy a genuine old profile, terminate R6 after a committed request, restore and disable."""
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from host import launch


def req(base, path, body=None, who=None, status=200):
    headers = {'Content-Type':'application/json','X-AIWorld':'1'}
    if who is not None:
        headers['X-Form-Actor']=str(who)
    try:
        with urlopen(Request(base+path,headers=headers,data=None if body is None else json.dumps(body).encode()),timeout=10) as r:
            assert r.status==status
            if path.startswith('/api/forms'):
                assert 'no-store' in r.headers.get('Cache-Control','')
            return json.load(r)
    except HTTPError as e:
        assert e.code==status,(path,e.code,e.read()[:160])


def scenario(root, seed):
    old=root/'old'
    live=root/'copy'
    with launch(old,False,binary=os.environ['AIWORLD_LEGACY']) as (base,_):
        init=req(base,'/app/api/worlds',dict(name='Тест '+str(seed),residents=16,seed=seed))
        world=init['id']
        data=req(base,'/api/world')
        ids=[r['id'] for r in data['residents'] if r['age']>=18 and r['cash_uah']>130][:3]
        owner,a,b=ids
    shutil.copytree(old,live)
    start='/app/api/worlds/'+world+'/open'
    desk=lambda actor:req(base,'/api/forms/desk',dict(world_id=world),actor)
    def issue(key,actor,intent):
        snap=desk(actor)
        return dict(request_id=key,world_id=world,actor=actor,expected_revision=snap['revision'],
                    expected_minute=snap['minute'],intent=intent)

    with launch(live) as (base,proc):
        req(base,start,{})
        assert req(base,'/api/world')['digest']==data['digest']
        req(base,'/api/forms/desk',dict(world_id=world),status=403)
        req(base,'/api/forms/desk',dict(world_id='different'),a,status=409)
        cmd=issue('announce',owner,dict(kind='publish',previous=None,
            terms=dict(title='Открытый урок',service=dict(kind='booking',start_minute=2800,
                duration_minutes=45),unit_minor=12345,source=None)))
        assert req(base,'/api/forms',cmd,b)['reason']=='unavailable'
        assert req(base,'/api/forms',cmd,owner)['accepted']
        target=desk(a)['pages'][0]['target']
        cmd=issue('lost',a,dict(kind='submit',target=target,answer=dict(kind='booking'),total_minor=12345))
        result=req(base,'/api/forms',cmd,a)
        assert result['accepted']
        proc.kill()
        proc.wait(timeout=5)

    with launch(live) as (base,_):
        req(base,start,{})
        for _ in range(10):
            previous=req(base,'/api/forms',cmd,a)
            assert previous['event_refs']==result['event_refs'] and previous['reason']=='replayed'
        assert len(desk(owner)['entries'])==len(desk(a)['entries'])==1 and not desk(b)['entries']
        assert not req(base,'/api/forms?world_id='+world)['entries']
        duplicate=req(base,'/app/api/worlds/'+world+'/duplicate',dict(name='Другая история',reseed=False))
        req(base,'/app/api/worlds/'+duplicate['id']+'/open',{})
        req(base,'/api/forms',cmd,a,status=409)
        other=req(base,'/api/forms/desk',dict(world_id=duplicate['id']),a)
        assert not other['entries'] and not other['pages']
        req(base,start,{})
        assert len(desk(owner)['entries'])==1
        digest=req(base,'/api/world')['digest']

    with launch(live,False) as (base,_):
        req(base,start,{})
        assert req(base,'/api/world')['digest']==digest
        req(base,'/api/forms',cmd,a,status=404)
        req(base,'/api/forms?world_id='+world,status=404)
    with launch(live) as (base,_):
        req(base,start,{})
        assert desk(a)['entries'][0]['submission_id']==result['event_refs'][0]
    files=list(old.rglob('world.db'))
    assert len(files)==1
    with sqlite3.connect(files[0]) as conn:
        assert conn.execute("SELECT count(*) FROM events WHERE kind='site_form'").fetchone()[0]==0
    print(json.dumps(dict(seed=seed,old_digest=data['digest'],new_digest=digest,seq=result['event_refs'][0],
                          ids=ids,confirmed_after_kill=10,copy_rows=0,off=404)),flush=True)


for seed in range(int(sys.argv[1]),int(sys.argv[1])+3):
    with tempfile.TemporaryDirectory() as root:
        scenario(Path(root),seed)
