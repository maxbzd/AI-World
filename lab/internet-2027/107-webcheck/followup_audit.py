"""Independent read-only audit of the second February packet. Empty evidence fails."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
from statistics import median

from audit import need, rows

HERE = Path(__file__).resolve().parent
EVENTS = [
    ('registry','create_site','site'), ('address','register','lease'),
    ('builder','create','page'), ('builder','publish','publication1'),
    ('site_form','publish',None), ('site_form','publish',None),
    ('address','bind','binding1'), ('site_form','submit','application'),
    ('builder','collaborate',None), ('builder','save',None),
    ('builder','publish','publication2'), ('site_form','publish',None),
    ('address','bind','binding2'), ('site_form','submit','booking'),
    ('registry','visibility','hide'), ('registry','visibility','show'),
    ('builder','withdraw','withdrawn'),
]


def check(row):
    start, end = row['initial'], row['final']
    need(start['head'] == 17 and start['minute'] == end['minute'] == 0, 'snapshot')
    need(start['balance_minor'] - end['balance_minor'] == 100, 'lost money')
    need(start['digest'] != end['digest'] and end['head'] == 17+len(EVENTS), 'unchanged')
    expected = []
    for seq, (feature, action, label) in enumerate(EVENTS, 18):
        if label is not None:
            need(row[label] == seq, label)
        expected.append([seq, feature, action])
    need(row['trace'] == expected, 'trace')
    need(re.fullmatch('[a-f0-9]{64}',row['journal_sha256']), 'digest')
    need(re.fullmatch(r'w\d{8}-\d{6}(?:-\d+)?',row['world_id']), 'game world')
    need(row['old_quote_rejected'] == ['stale','unavailable','price'], 'price reasons')
    need([row[k] for k in ('old_minor','new_minor','form_minor','lease_minor','retained_receipts')] ==
         [7891,7906,0,100,2], 'minor units')
    need([row[k] for k in ('stock_form_buttons','mounted_form_buttons','editor')] ==
         [0,2,'no_attachment_control'], 'client boundaries')
    need(all(row[k] is True for k in ('owner_hidden','with_owner_restored','old_version_pinned',
                                     'current_booking_replayed')), 'capability')
    cross=row['cross']
    need(cross['other'] != row['world_id'] and cross['head'] == 17 and cross['recovered'] is True
         and cross['archive_flash'] is False and cross['form_flash'] is False, 'two worlds')
    need(all(row[k] > 0 for k in ('read_ms','form_ms','revoked_ms')), 'timings')


def corruptions(r):
    cases=[('old_minor',7906),('withdrawn',33),('owner_hidden',False),('trace',r['trace'][:-1]),
           ('journal_sha256','0'),('editor','attached'),('form_minor',7906),('retained_receipts',1),
           ('stock_form_buttons',2),('old_quote_rejected',['price']),
           ('cross',dict(r['cross'],form_flash=True))]
    cases += [('final',dict(r['final'],balance_minor=r['final']['balance_minor']-7906))]
    for k,value in cases:
        bad=copy.deepcopy(r)
        bad[k]=value
        try:
            check(bad)
        except ValueError:
            continue
        raise ValueError('undetected mutation '+k)
    return len(cases)


def audit(folder):
    expected=[(107751,390),(107752,1440),(107861,390),(107862,1440)]
    records=rows(folder/'first.jsonl')+rows(folder/'independent.jsonl')
    need([(x['seed'],x['width']) for x in records] == expected, 'empty/incorrect sample')
    hashes=set()
    mutations=0
    for r in records:
        check(r)
        mutations+=corruptions(r)
        hashes.add(r['journal_sha256'])
    need(len(hashes)==4,'four independent journals')
    files=json.loads((folder/'screens.json').read_text())
    need(len(files)>=4 and {x.split('-')[0] for x in files}=={'390','1440'},'width')
    for name, sha in files.items():
        need(re.fullmatch(r'(390|1440)-[a-z0-9-]+\.jpg',name), 'safe image name')
        data=(folder/'screens'/name).read_bytes()
        need(data.startswith(b'\xff\xd8') and hashlib.sha256(data).hexdigest()==sha,'frame')
    return dict(worlds=4,events=sum(len(r['trace']) for r in records),corruptions=mutations,screens=len(files),
                median={k:median(r[k] for r in records) for k in ('read_ms','form_ms','revoked_ms')},
                month='BLOCKED', reasons=['January not accepted','no native attachment in builder editor',
                                          'coupling requires the explicitly mounted #104 bridge'])


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--evidence',type=Path,default=HERE/'followup-evidence')
    ap.add_argument('--month',action='store_true')
    args=ap.parse_args()
    print(json.dumps(audit(args.evidence),indent=2,ensure_ascii=False))
    if args.month:
        raise SystemExit(2)
