"""Recheck the synthetic evidence, independently of the UI runner. Never a release gate."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
from statistics import median

HERE = Path(__file__).resolve().parent


def need(condition, text):
    if not condition:
        raise ValueError(text)


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def verify(x):
    wid = x['world_id']
    actors = x['actors']
    need(len(actors) == len(set(actors)) == 3 and all(type(a) is int and a > 0 for a in actors), 'actors')
    need(x['initial']['head'] == 17 and x['initial']['minute'] == 0, 'initial')
    need(x['control_day'] == x['untouched'] and x['control_day']['minute'] == 1440, 'A/A vs off')
    need(all(x[k] > 0 for k in ('day_ms','earlier_ms','base_day_ms','rss_kib')), 'measurements')
    need(x['second_author'] == actors[2], 'author')
    need(x['browser101'] == 'page_refused', 'real browser restriction')
    need(re.fullmatch('[a-f0-9]{64}', x['journal_sha256']), 'digest')
    need(x['switch']['other'] != wid and x['switch']['before'] == x['switch']['after'] == x['final'],
         'world switch')
    need(x['switch']['other_initial']['head'] == 17, 'fresh world')
    # Independent order and event kinds. Do not accept an empty or truncated run.
    d = x['variant_day']['head']
    need(d > 33 and x['variant_day']['minute'] == 1440, 'no world step')
    keys = ['site','first_lease','host','note','page','first','form',None,'first_binding','application',
            None,None,'second','withdrawn',None,'third','second_site','second_lease','second_page',None,
            'second_binding',None,'sale','close','cancel']
    expected = [
        'registry/create_site', 'address/register','hosting/rent','library/save','builder/create',
        'builder/publish','site_form/publish','builder/save','address/bind','site_form/submit',
        'builder/collaborate','builder/save','builder/publish','builder/withdraw','builder/save','builder/publish',
        'registry/create_site','address/register','builder/create','builder/publish','address/bind',
        'registry/offer','registry/buy','registry/close','site_form/cancel']
    trace = []
    groups = {}
    for i, (key, pair) in enumerate(zip(keys, expected, strict=True)):
        seq = 18+i if i < 16 else d+1+i-16
        kind, act = pair.split('/')
        if key:
            need(type(x[key]) is int and x[key] == seq, 'event '+key)
        groups.setdefault(kind,[]).append(seq)
        trace.append([seq,0 if i < 16 else 1440,kind,act])
    need(x['trace'] == trace and x['events'] == groups, 'trace')
    need(x['final']['head'] == d+9 and x['final']['minute'] == 1440, 'end')
    need(x['final']['balance_minor'] == x['variant_day']['balance_minor']-100, 'second lease or sale')
    for link, site, page, lease, binding in [
            (x['old_link'],'site','page','first_lease','first_binding'),
            (x['new_link'],'second_site','second_page','second_lease','second_binding')]:
        need(link['world_id'] == wid and link['address'] == 'club.sim/start', 'scope')
        need(link['destination'] == dict(world_id=wid, kind='page', id=x[page], site_id=x[site], version=1), 'pointer')
        need(link['hops'] == [dict(domain_id=x[lease], tenure_seq=x[lease], binding_seq=x[binding])], 'tenure')
    need(x['alternatives'] == dict(by_name=x['second_page'],stale_copy=x['page'],
         pinned_after_withdraw=None,old_still_public=x['third']), 'alternatives')
    need(x['spend'] == dict(domain=100,hosting=1200,second_domain=100,transfer=345,
         reader_application=0,archive=0), 'charges')
    need('Черновик_107' not in str(x) and 'Материал_107' not in str(x), 'private')


def corruptions(x):
    for key, sub, value in [
        ('old_link','world_id','unrelated'), ('second_author',None,x['actors'][0]),
        ('application',None,0), ('first_binding',None,1), ('cancel',None,x['cancel']+1),
        ('trace',None,x['trace'][:-1]),('events','site_form',[]),('final','balance_minor',0),
        ('untouched','minute',1), ('alternatives','pinned_after_withdraw',x['page']),
        ('switch','other',x['world_id']), ('new_link','destination',x['old_link']['destination']),
        ('new_link','hops',x['old_link']['hops']),('browser101',None,'success'),
        ('spend','hosting',2400),('template',None,'Материал_107')]:
        y = copy.deepcopy(x)
        if sub:
            y[key][sub] = value
        else:
            y[key] = value
        try:
            verify(y)
        except ValueError:
            continue
        raise ValueError('undetected mutation: '+key)


def check(items, seed):
    need([x['seed'] for x in items] == list(range(seed,seed+3)), 'seeds')
    need([x['width'] for x in items] == [390,768,1440], 'widths')
    for x in items:
        verify(x)
        corruptions(x)


def audit(evidence):
    series = []
    for name, first in [('pilot',107001), ('clean',107501)]:
        entries = rows(evidence/(name+'.jsonl'))
        check(entries,first)
        series.extend(entries)
    try:
        check([],107001)
    except ValueError:
        pass
    else:
        raise ValueError('empty input accepted')
    need([x['seed'] for x in rows(HERE/'base.jsonl')] == [107001,107002,107003], 'control seeds')
    for a,b in zip(rows(HERE/'base.jsonl'),series[:3],strict=True):
        need(a.pop('status') == [404,404] and a.pop('seed') == b['seed'] and a == b['initial'], 'old save')
    old, = rows(HERE/'evidence/consent-before.jsonl')
    need(old['seed'] == 107009 and old['owner_in_card'] and old['owner_in_edition'], 'pre-guard witness')
    privacy = rows(evidence/'consent.jsonl')
    need([v['seed'] for v in privacy] == [107009,107901,107902], 'consent seeds')
    for v in privacy:
        need([v[k] for k in ('published','hide','show')] == [20,21,22], 'consent events')
        need(v['restored'] is True and all(v[k] is False for k in
             ('listed_after_hide','owner_in_card','owner_in_edition')), 'consent revoked')
    january = json.loads((evidence/'january.json').read_text())
    need(january['status'] == 'BLOCKED' and set(january['reasons']) ==
         {'stale feed','non-idempotent legacy operation','no joint run of 92 through 98'}, 'stale month status')
    pins = json.loads((HERE/'manifest.json').read_text())
    for n in range(99,107):
        need(re.fullmatch('[a-f0-9]{40}',pins[str(n)]['sha']), 'pin')
    files = json.loads((evidence/'screens.json').read_text())
    need(len(files) >= 6 and {k.split('-')[0] for k in files} == {'390','768','1440'}, 'screens')
    for name, digest in files.items():
        need(re.fullmatch(r'\d{3,4}-[a-z0-9-]+\.jpg',name), 'image name')
        body = (evidence/'screens'/name).read_bytes()
        need(body.startswith(b'\xff\xd8') and hashlib.sha256(body).hexdigest() == digest, 'frame')
    return dict(archive_worlds=len(series), mutations=len(series)*16+1, screens=len(files),
                median={k:median(x[k] for x in series) for k in ('earlier_ms','base_day_ms','day_ms','rss_kib')},
                month='BLOCKED', reasons=['January not accepted','№101 does not render page targets',
                                            'no automatic form transition from a site'])


if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--month',action='store_true')
    p.add_argument('--evidence',type=Path,default=HERE/'evidence')
    args=p.parse_args()
    print(json.dumps(audit(args.evidence),ensure_ascii=False,indent=2))
    if args.month:
        raise SystemExit(2)
