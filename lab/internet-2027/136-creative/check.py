"""Paired R6 worlds, a true replay of editing commands and negative controls."""
from desktop import launch
import json
from pathlib import Path
from shutil import copytree
import tempfile
import sys


class Session:
    def __init__(self, desktop, wid):
        self.h, self.wid = desktop, wid
        self.token = self.actor = None
        self.view = self.call('read')
        self.steps = []
        self.receipts = []
        self.denials = []

    def call(self, kind, expect=200, **data):
        return self.h.api('/app/api/creative', dict(world_id=self.wid, op=dict(kind=kind, **data)),
                          token=self.token, expect=expect)

    def enter(self, actor):
        self.view = self.call('enter', actor=actor, confirm_god=True)
        self.token = self.view.pop('token')
        self.actor = actor
        assert self.view['actor'] == actor

    def act(self, kind, denied=None, **data):
        cmd = dict(kind=kind, **data)
        r = dict(world_id=self.wid, actor=self.actor, action=cmd,
                 expected_minute=self.view['minute'], expected_revision=self.view['revision'],
                 request_id=f"desktop-{len(self.steps)}")
        response = self.call('command', request=r)
        new = self.call('read')
        if denied:
            assert response['reason'] == denied and not response['accepted'], response
            self.denials.append(kind+':'+denied)
            assert self.view == new, (denied, response)
            return
        assert response['accepted'] and response['reason'] == 'applied', (response, cmd)
        assert response['amount_minor'] == response['cost_minutes'] == 0
        seq = self.view['revision']+1
        assert response['event_refs'] == [seq] and new['revision'] == seq
        replay = self.call('command', request=r)
        assert replay['reason'] == 'replayed' and replay['event_refs'] == [seq]
        self.view = new
        self.steps.append(r)
        self.receipts.append((seq,self.actor,kind))
        return seq

    def draw(self, title, offset):
        pixels=''.join(str(((j+offset)*7//9)%6) for j in range(36))
        return dict(kind='tile',id=self.act('draw',title=title,pixels=pixels))

    def board(self, title, source, partner=None):
        return self.act('make', title=title, role='illustrator', contact=True, source=source,
                        partner=partner, layout='grid')


def project(h, wid, revoke=False):
    s = Session(h,wid)
    a,b,c,d = [p['id'] for p in s.view['people'][:4]]
    assert not s.view['cases'] and 'materials' not in s.view
    s.call('command', expect=403, request=dict(world_id=wid,actor=a,expected_revision=17,
        expected_minute=s.view['minute'],request_id='guest',action=dict(kind='withdraw',board=1)))
    s.call('enter', expect=403, actor=a, confirm_god=False)
    s.enter(a)
    first=s.draw('Паруса',0)
    board=s.board('Мозаика',first,b)
    s.act('publish','unavailable',board=board)
    s.enter(b)
    assert s.view['drafts'][0]['id']==board
    s.act('join','unavailable',board=board,source=first,role='author',contact=True)
    second=s.draw('Огни',3)
    s.act('join',board=board,source=second,role='layout',contact=False)
    s.act('arrange',board=board,layout='lead')
    s.enter(c)
    assert not s.view['drafts']
    solo=s.board('Квадрат',s.draw('Ночь',7))
    s.act('publish',board=solo)
    s.enter(a)
    s.act('publish',board=board)
    s.act('shot','unavailable',board=board,source=second)
    s.act('shot',board=board,source=first)
    s.enter(b)
    s.act('shot',board=board,source=second)
    s.enter(d)
    assert len(s.view['cases'])==2 and len(s.view['shots'])==2
    shared=next(x for x in s.view['cases'] if x['id']==board)
    assert [(x['author'],x['source']) for x in shared['blocks']]==[(a,first),(b,second)]
    profiles=s.view['profiles']
    assert profiles=={str(a):[board],str(b):[board],str(c):[solo]}
    # Counterfactuals on exactly the same works. Independent materialized
    # copies are not notified when an author removes a profile reference.
    copies=[(person,k) for person,case_ids in profiles.items() for k in case_ids]
    dynamic={k for _, k in copies}
    s.act('invite','unavailable',board=board,recipient=b)
    inv=s.act('invite',board=board,recipient=a)
    s.act('invite','duplicate',board=board,recipient=a)
    s.enter(a)
    assert s.view['letters'][0]['id']==inv
    s.act('answer',invitation=inv,accept=True)
    s.enter(d)
    assert s.view['letters'][0]['status']=='interested'
    h.close()
    h.load(wid)
    s.call('read',expect=403)
    s.token=None
    s.enter(d)
    assert s.view['letters'][0]['status']=='interested'
    if revoke:
        s.enter(b)
        s.act('withdraw',board=board)
        s.enter(d)
        s.act('invite','unavailable',board=board,recipient=a)
        assert s.view['letters']==[] and s.view['shots']==[]
    h.close()
    h.load(wid)
    s.token=None
    guest=s.call('read')
    assert all(k not in guest for k in ('materials','drafts','letters'))
    if revoke:
        assert guest['profiles']=={str(c):[solo]}
        assert [x['id'] for x in guest['cases']]==[solo]
        assert 'Паруса' not in json.dumps(guest,ensure_ascii=False)
    else:
        assert guest['profiles']==profiles and len(guest['shots'])==2
    data=h.api('/api/events?after=17')
    assert data['last_seq']==data['head_seq']==guest['revision']
    assert len(data['events'])==len(s.steps)
    assert all(row['payload']=={'type':'creative'} and row['subject'] is None for row in data['events'])
    if revoke:
        copies=[(person,k) for person,k in copies if person!=str(b)]
    still_open={x['id'] for x in guest['cases']}
    by_link=dynamic & still_open
    assert by_link==still_open and len(by_link)==(1 if revoke else 2)
    assert sum(k not in still_open for _,k in copies)==int(revoke)
    return dict(copied_cards=len(copies), stale_copies=sum(k not in still_open for _,k in copies),
                resolved_links=len(by_link),
                receipts=s.receipts, rejected=s.denials, accepted=len(s.receipts),
                same_retries=len(s.receipts), visible=len(guest['cases']),
                references=sum(map(len,guest['profiles'].values())), shots=len(guest['shots']),
                state=guest)


def exercise(baseline,variant,seed):
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        old=folder/'initial'
        with launch(baseline, old) as h:
            wid=h.make(seed)
            h.close()
        result={}
        for arm in ['stock','off','on','repeat','withdraw']:
            profile=folder/arm
            copytree(old,profile)
            with launch(baseline if arm=='stock' else variant,profile,arm not in ['stock','off']) as h:
                h.load(wid)
                if arm in ('stock','off'):
                    h.api('/app/api/creative', dict(world_id=wid,op=dict(kind='read')),expect=404)
                    info={}
                else:
                    info=project(h,wid,arm=='withdraw')
                info.update(h.week(wid))
                if arm in ('on','withdraw'):
                    # Feature off still replays the save in the new build.
                    assert info['creative']==info['accepted']
                result[arm]=info
            if arm=='withdraw':
                with launch(variant,profile) as h:
                    h.load(wid)
                    h.api('/app/api/creative',dict(world_id=wid,op=dict(kind='read')),expect=404)
                    assert h.api('/api/events')['head_seq']==info['creative']+info['ordinary']
        assert result['on']['state']==result['repeat']['state']
        assert result['on']['receipts']==result['repeat']['receipts']
        assert len(set(x['journal_sha256'] for x in result.values()))==1
        for x in result.values():
            x.pop('state',None)
        print(json.dumps(dict(seed=seed,world=wid,arms=result),ensure_ascii=False),flush=True)


if __name__=='__main__':
    for seed in (range(13621,13627) if '--holdout' in sys.argv else (13601,13602)):
        exercise(sys.argv[1],sys.argv[2],seed)
