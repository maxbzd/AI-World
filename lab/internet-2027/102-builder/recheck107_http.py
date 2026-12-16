"""Normal Desktop roles in temporary synthetic profiles, using exact #103 and #92."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.parse import urlencode

from recheck107 import LAB


def check(root, seed):
    sys.path.insert(0, str(root/'recipe'/LAB))
    from desktop import desktop

    binary = Path(os.environ['AIWORLD_BINARY']).resolve()
    with tempfile.TemporaryDirectory(prefix='builder102-consent107-') as tmp:
        profile = Path(tmp)
        (profile/'.synthetic107').touch()
        with desktop(profile, binary) as game:
            wid = game.create(seed)
            state = game.api('/api/world')
            assert not state['businesses'] and all(not p.get('real') for p in state['residents'])
            actor = next(p['id'] for p in state['residents'] if p['age'] >= 18)
        def registry(kind, target=None, **payload):
            req = dict(world_id=wid, seed=seed, actor=actor, op='registry', target=target,
                       action=dict(kind=kind,payload=payload) if payload else dict(kind=kind))
            db = profile/'worlds'/wid/'world.db'
            reply = json.loads(subprocess.check_output([binary.parent/'examples/owner107', db,
                                                        json.dumps(req,ensure_ascii=False)]))
            assert reply['delta_minor']==0 and reply['receipt']['accepted']
            return reply['receipt']['result'],reply['seq']

        auth = {'X-Builder-Actor':str(actor)}
        site, setup = registry('create_site', name='Цветовая мастерская', app=None,
                               business_id=None, visibility='public')

        def opened(game):
            game.api(f'/app/api/worlds/{wid}/open',{})
            assert game.api('/api/world')['world_id']==wid

        def write(game, action, page=None):
            tip=game.snapshot()
            request=dict(world_id=wid,actor=actor,target=page,action=action,
                         expected_revision=tip['head'],expected_minute=tip['minute'],
                         request_id=f'102-disclosure:{tip["head"]}')
            first=game.api('/api/builder',request,auth)
            second=game.api('/api/builder',request,auth)
            assert first['accepted'] and first['reason']=='applied' and second['reason']=='replayed'
            assert first['event_refs']==second['event_refs']==[tip['head']+1]
            assert first['amount_minor']==first['cost_minutes']==0
            assert game.snapshot()['head']==tip['head']+1
            return first

        def read(game, **fields):
            return game.api('/api/builder?'+urlencode(dict(world_id=wid,**fields)))['data']

        with desktop(profile,binary) as game:
            opened(game)
            # Same creation packet, cursor and authenticated desk used by template #103.
            proposal = game.api('/api/templates',dict(world_id=wid,goals=['club']),auth)
            assert proposal['actor']==actor and proposal['revision']==setup
            payload=proposal['proposal']['payload']
            assert game.api('/api/builder?'+urlencode(dict(world_id=wid,after=2**53-1)))['revision']==setup
            template=write(game,dict(kind='create',payload=payload))
            tpl=game.api('/api/builder/desk',dict(world_id=wid,page_id=template['page_id']),auth)['data']
            assert tpl['owner'] and tpl['owner_id']==tpl['author']==actor and tpl['has_draft']
            assert tpl['content']==payload['content'] and tpl['route']==payload['route']
            assert read(game)==[]
            content = {'title':'Городская зарисовка','blocks':[
                {'kind':'text','text':'Цвет и перспектива.'},{'kind':'contacts','resident_id':actor}]}
            linked=write(game,dict(kind='create',payload=dict(site_id=site['id'],route='/diary',content=content)))
            pid=linked['page_id']
            published=write(game,dict(kind='publish'),pid)['event_refs'][0]
            version=dict(site_id=site['id'],page_id=pid,version=1)
            assert read(game,diary_owner=actor)==[]
            anon=read(game,**version)
            assert anon['published_seq']==published
            assert anon['content']['blocks']==content['blocks'][:1]
            assert 'author' not in anon and 'owner_id' not in anon
            [card]=read(game)
            assert card['page_id']==pid and 'owner_id' not in card

        site, grant_seq = registry('visibility',site,visibility='public_with_owner')
        with desktop(profile,binary) as game:
            opened(game)
            named=read(game,**version)
            assert named['published_seq']==published and named['owner_id']==named['author']==actor
            assert named['content']==content and read(game,diary_owner=actor)==read(game)
        site, redact_seq = registry('visibility',site,visibility='public')
        with desktop(profile,binary) as game:
            opened(game)
            assert read(game,**version)==anon and not read(game,diary_owner=actor)
            assert 'owner_id' not in read(game)[0]
            desk=game.api('/api/builder/desk',dict(world_id=wid,page_id=pid),auth)['data']
            assert desk['owner_id']==actor and desk['content']==content
        _, close_seq = registry('close',site)
        with desktop(profile,binary) as game:
            opened(game)
            assert read(game,**version) is None and read(game)==[]
            assert game.snapshot()['head']==close_seq
    return dict(seed=seed, linked_publish=published, grant=grant_seq, redacted=redact_seq,
                closed=close_seq, template_create_and_desk=True, one_write_per_command=True,
                same_release_after_reopen=True, hidden_diary_excluded=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('out',type=Path)
    ap.add_argument('seeds',type=int,nargs='+')
    args=ap.parse_args()
    for seed in args.seeds:
        print(json.dumps(check(args.out.resolve(),seed)),flush=True)
