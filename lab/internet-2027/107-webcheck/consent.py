"""Privacy regression: revoke owner disclosure while leaving the registered site public.

Only synthetic sites, while the real R6 engine is stopped between operator commands.
No hidden contents in the output. Canary is an intentionally public, synthetic title.
"""
import argparse
import json
import os
from pathlib import Path
import tempfile

from desktop import desktop
from route import BINARY, Session, command, owner


def check(root, seed):
    root.mkdir(exist_ok=True)
    (root/'.synthetic107').touch()
    with desktop(root,BINARY) as app:
        wid = app.create(seed)
        who = next(r['id'] for r in app.api('/api/world')['residents'] if r['age'] >= 18)
    site = owner(root,wid,seed,who,'registry',action=command(
        'create_site',name='Публичная студия',app=None,business_id=None,visibility='public_with_owner'))
    ref = site['receipt']['result']
    with desktop(root,BINARY) as app:
        s = Session(app,wid)
        page = s.edit(who,None,'create',site_id=ref['id'],route='/start',
                      content=dict(title='Студия',blocks=[dict(kind='text',text='Суббота')]))['page_id']
        published = s.edit(who,page,'publish')['revision']
        assert s.issue(ref,page,1)['owner_id'] == who
    hide = owner(root,wid,seed,who,'registry',ref,command('visibility',visibility='public'))
    with desktop(root,BINARY) as app:
        s = Session(app,wid)
        before = app.snapshot()
        card = s.public('builder')['data']
        full = s.issue(ref,page,1)
        assert before == app.snapshot()
    show = owner(root,wid,seed,who,'registry',hide['receipt']['result'],
                 command('visibility',visibility='public_with_owner'))
    with desktop(root,BINARY) as app:
        s = Session(app,wid)
        assert s.issue(ref,page,1)['owner_id'] == who
        assert s.issue(ref,page,1)['published_seq'] == published
    return dict(seed=seed,world_id=wid,published=published,hide=hide['seq'],show=show['seq'],
                listed_after_hide=bool(card),owner_in_card=any('owner_id' in c for c in card),
                owner_in_edition=bool(full and 'owner_id' in full),restored=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('seeds',nargs='+',type=int)
    args = parser.parse_args()
    assert __debug__ and Path('pins.json').is_file()
    results = []
    for seed in args.seeds:
        with tempfile.TemporaryDirectory() as td:
            r = check(Path(td),seed)
            print(json.dumps(r),flush=True)
            results.append(r)
    if any(v['owner_in_card'] or v['owner_in_edition'] for v in results):
        raise SystemExit(2)
