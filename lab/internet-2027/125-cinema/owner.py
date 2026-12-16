"""Exercise the shipped owner CLI, including repeated processes and old copies.

Usage: python3 owner.py STOCK_DRIVER NEW_DRIVER CINEMA 125001 [125002 ...]
Writes one JSON line per seed. The drivers differ *only* by the engine revision.
All files under private TemporaryDirectory, no preconfigured profiles.
"""
import collections
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

STOCK, NEW, CINEMA = map(os.path.abspath, sys.argv[1:4])
DAY = 1440


def cli(argv, payload=None, enabled=False, refuse=False):
    env = dict(os.environ)
    env.pop('AIWORLD_CINEMA', None)
    if enabled:
        env['AIWORLD_CINEMA'] = '1'
    proc = subprocess.run(list(map(str, argv)), env=env, capture_output=True,
                          input=json.dumps(payload), text=True, timeout=240)
    if refuse:
        assert proc.returncode == 2, (argv, proc.returncode, proc.stdout, proc.stderr)
        rejection = json.loads(proc.stderr)
        assert rejection['accepted'] is False, rejection
        return rejection['reason']
    assert not proc.returncode, (argv, proc.returncode, proc.stderr)
    return json.loads(proc.stdout)


def journal(path):
    db = sqlite3.connect('file:' + str(path) + '?mode=ro', uri=True)
    try:
        yield from db.execute('select seq,t,kind,subject,payload from events order by seq')
    finally:
        db.close()


def digest(path):
    h = hashlib.sha256()
    for seq, minute, tag, actor, raw in journal(path):
        if tag == 'cinema_v1':  # The only profile-local field, including in an old copied save.
            record = json.loads(raw)['record']
            record['request']['world_id'] = '<file>'
            raw = json.dumps(record, sort_keys=True)
        h.update((json.dumps((seq, minute, tag, actor, raw)) + '\n').encode())
    return h.hexdigest()


def details(db, after, viewer, author):
    counts = collections.Counter()
    events = []
    for seq, t, k, who, raw in journal(db):
        if seq <= after:
            continue
        p = json.loads(raw)
        if k == 'cinema_v1':
            assert who is None
            rec = p['record']
            req, rc = rec['request'], rec['receipt']
            assert req['expected_revision'] == seq - 1 and rc['seq'] == seq
            assert req['expected_minute'] == t
            if req['actor'] == viewer:
                counts['cinema_minutes'] += rc['cost_minutes']
            events.append(dict(t=t, actor=req['actor'], kind=req['action']['kind'],
                               input=req['action'], request_id=req['request_id'], **rc))
        if k == 'work_monthly' and who == author and p['work'] == 1:
            counts['model_royalties'] += p['income_minor']
        if k != 'action_resolved' or who != viewer:
            continue
        for a in p['actions']:
            if not a['ok']:
                continue
            verb = a['primitive']['kind']
            counts['action_minutes'] += a['minutes']
            counts['leisure_actions'] += int(verb == 'leisure')
            counts['social_actions'] += int(verb in ('meet','message','date','host_event'))
            if verb=='leisure':
                counts['leisure_minutes'] += a['minutes']
            if verb=='spend_time' and a['primitive'].get('activity')=='work_extra':
                counts['extra_work_minutes'] += a['minutes']
            counts['work_actions'] += int(verb in ('start_business','hire','create_work','ask_raise'))
    return dict(counts), events


class Route:
    def __init__(self, path):
        self.path = path
        self.base = [CINEMA, '--db', path]
        self.rejections = []
        self.refresh()

    def refresh(self):
        x = cli(self.base+['catalog'], enabled=True)
        assert x['simulation'] and all('position' not in c for c in x['cards'])
        self.world, self.rev, self.t = x['world_id'], x['revision'], x['now']
        self.cards = x['cards']

    def desk(self, actor):
        return cli(self.base+['--god',actor,'desk'],enabled=True)['god']

    def act(self, who, action, fail=None, again=False):
        q = dict(world_id=self.world,actor=who,expected_revision=self.rev,
                 expected_minute=self.t,request_id=f'viewer-{who}-{self.rev}',action=action)
        args = self.base+['--god',who,'send']
        v = cli(args,q,True,fail is not None)
        if fail is not None:
            assert fail in v, (fail,v,action)
            self.rejections.append(fail)
            return None
        out = v['god']
        assert out['accepted'] and not out['replayed']
        assert out['revision']==self.rev+1==out['receipt']['seq']
        self.rev+=1
        if again:
            prior=cli(args,q,True)['god']
            assert prior['replayed'] and prior['receipt']==out['receipt'] and prior['revision']==self.rev
        return out['receipt']

    def to(self, target):
        assert target > self.t
        y=cli([NEW,'tick',self.path,target-self.t])
        self.rev,self.t=y['events'],y['now']
        assert self.t==target
        return y


def people(y):
    return {r['id']:r for r in y['people']}


def route(path, old, full):
    s=Route(path)
    assert not s.cards and s.rev==old['events'] and s.t==old['now']
    now=s.t
    r=people(old)
    a,b=[i for i in r if r[i]['films'] and r[i]['films'][0]['title']=='Тихое течение']
    assert r[a]['films'][0]['id']==r[b]['films'][0]['id']==1
    v=next(i for i in r if i not in (a,b) and r[i]['available'] and r[i]['cash']>=123)
    first=dict(premiere=now,until=now+5*DAY,price_minor=125)
    alt=dict(premiere=now+DAY,until=now+20*DAY,price_minor=123)
    release=dict(kind='release',work_id=1,minutes=30,service='youtube',window=first,
                 chapter=dict(series_id=None,series_title='Тихая вода',season=1,episode=1))
    source=s.act(a,release)['link']
    twin=s.act(b,release)['link']
    assert twin['title_id']!=source['title_id']
    issue=dict(kind='license',title_id=source['title_id'],service='netflix',window=alt,previous=None)
    premiere=s.act(a,issue)['link']
    if full:
        assert 'disabled' in cli(s.base+['catalog'],refuse=True)
        s.refresh()
        if output:=os.getenv('CINEMA_125_CAPTURE'):
            snapshot=cli(s.base+['catalog'],enabled=True)
            snapshot['world_id']='simulation-public-snapshot'
            Path(output).write_text(json.dumps(snapshot,ensure_ascii=False))
        s.act(v,dict(kind='start',link=premiere,minutes=15,quoted_minor=123),'before premiere')
        s.act(v,dict(kind='start',link=source,minutes=15,quoted_minor=126),'price changed')
    clip=s.act(v,dict(kind='start',link=source,minutes=15,quoted_minor=125))
    assert clip['cost_minutes']==15 and clip['amount_minor']==0
    accept=dict(kind='confirm',start_seq=clip['seq'])
    if full:
        s.act(v,accept,'too early')
    s.to(now+15)
    paused=s.act(v,accept)
    assert not paused['completed'] and paused['amount_minor']==0 and paused['position']==15
    moved=alt | {'premiere':now+9*DAY}
    later=s.act(a,issue | {'window':moved,'previous':premiere['license_seq']})['link']
    if full:
        s.act(v,dict(kind='review',link=source,stars=5,text='Клип'),'finish before review')
    one_week=s.to(now+7*DAY+15)
    mine=s.desk(v)['catalog']['cards']
    assert len(mine)==1 and mine[0]['link']==later and not mine[0]['available'] and mine[0]['position']==15
    for link,price,reason in [(source,125,'expired'),(premiere,123,'license changed'),(later,123,'before premiere')]:
        s.act(v,dict(kind='start',link=link,minutes=15,quoted_minor=price),reason)
    current=s.to(now+9*DAY)
    for day in range(5):
        if people(current)[v]['available']:
            break
        current=s.to(s.t+DAY)
    assert people(current)[v]['available'],('unavailable',v,s.t)
    resumed=s.act(v,dict(kind='start',link=later,minutes=15,quoted_minor=123))
    final=s.to(s.t+15)
    wallet=people(final)
    completion=s.act(v,dict(kind='confirm',start_seq=resumed['seq']),again=True)
    assert completion['completed'] and completion['amount_minor']==123 and completion['position']==30
    paid=people(cli([NEW,'read',path]))
    for i,delta in ((a,123),(b,0),(v,-123)):
        assert paid[i]['cash']-wallet[i]['cash']==delta
    assert paid[a]['films'][0]['income_minor']-wallet[a]['films'][0]['income_minor']==123
    s.act(v,dict(kind='review',link=later,stars=4,text='Тихий финал'))
    s.act(v,dict(kind='start',link=later,minutes=1,quoted_minor=123),'length or completed')
    s.refresh()
    assert s.cards[0]['reviews']==[[4,'Тихий финал']]
    follow=s.to(old['next'])
    prices,trace=details(path,old['events'],v,a)
    assert prices.get('model_royalties',0)==0
    assert prices['cinema_minutes']==30 and sum(e['amount_minor'] for e in trace)==123
    assert people(follow)[a]['films'][0]['income_minor']==r[a]['films'][0]['income_minor']+123
    return dict(author=a, twin=b, viewer=v, rejections=s.rejections, wait_days=day,
                week_at=one_week['now'], calendar_end=s.t, synthetic_adults=len(people(follow)),
                relations=people(follow)[v]['relations'], wallet_before=[wallet[i]['cash'] for i in (v,a,b)],
                wallet_after=[paid[i]['cash'] for i in (v,a,b)], own_minutes=prices, trace=trace,
                trace_sha=digest(path))


def run(seed, root):
    fresh,repeat,off,game,second=[root/f'{name}.db' for name in ('fresh','repeat','off','game','second')]
    stats=[]
    times=[]
    hashes=[]
    for binary,p in [(STOCK,fresh),(STOCK,repeat),(NEW,off)]:
        start=time.perf_counter()
        stats.append(cli([binary,'create',p,seed]))
        times.append(round(time.perf_counter()-start,3))
        hashes.append(digest(p))
    assert stats[0]==stats[1]==stats[2] and len(set(hashes))==1
    original=stats[0]
    for p in (game,second):
        shutil.copyfile(fresh,p)
    start=time.perf_counter()
    actual=route(game,original,seed==125001)
    duration=round(time.perf_counter()-start,3)
    reproduced=route(second,original,seed==125001)
    assert actual==reproduced
    assert digest(fresh)==hashes[0]
    control=cli([STOCK,'tick',repeat,original['next']-original['now']])
    base,none=details(repeat,original['events'],actual['viewer'],actual['author'])
    assert not none
    return dict(seed=seed,baseline_events=original['events'],baseline_sha=hashes[0],
                world_digest=original['digest'],stock_repeat_off_seconds=times,
                copies_match=True,route_repeat=True,full_cli_seconds=duration,
                peak_child_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
                base=base,base_relations=people(control)[actual['viewer']]['relations'],**actual)


if __name__=='__main__':
    assert not sys.flags.optimize and len(sys.argv)>4
    for n in map(int,sys.argv[4:]):
        with tempfile.TemporaryDirectory(prefix='r6-cinema-') as tmp:
            print(json.dumps(run(n,Path(tmp)),ensure_ascii=False,sort_keys=True),flush=True)
