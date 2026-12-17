"""Independent validation of new native traces and the verified frame set."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
from statistics import median

from audit import need, rows

HERE=Path(__file__).resolve().parent
K=(
    ('registry','create_site'),('address','register'),('builder','create'),
    ('site_form','publish'),('site_form','publish'),('builder','publish'),('address','bind'),
    ('site_form','attach'),('site_form','attach'),('site_form','submit'),('builder','collaborate'),
    ('builder','save'),('builder','publish'),('site_form','publish'),('site_form','attach'),
    ('site_form','attach'),('address','bind'),('site_form','submit'),('registry','visibility'),
    ('registry','visibility'),('builder','withdraw'),
)


def validate(x,browser_native=False):
    a,b=x['begin'],x['end']
    need(a['head']==17 and b['head']==38 and a['minute']==b['minute']==0,'clock/journal')
    need(a['balance_minor']-b['balance_minor']==100 and a['digest']!=b['digest'],'money/state')
    need([x[k] for k in ('site','lease','page','pub1','bind1','pub2','bind2','hidden','restored','withdrawn')]
         ==[18,19,20,23,24,30,34,36,37,38],'object IDs')
    need(x['attach']==[25,26,32,33] and x['receipts']==[27,35],'native commands')
    need(x['trace']==[[i,*k] for i,k in enumerate(K,18)],'independent event order')
    if browser_native:
        need(x['stock_buttons'] is None and x['mounted_buttons']==2 and x['browser_client']=='pinned-native',
             'native browser with no legacy browser patch')
        need(x['click_flow'][:4]==['follow','card','follow','navigation'], 'exact click order')
    else:
        need([x['stock_buttons'],x['mounted_buttons']]==[0,2],'not a stock UI')
    need(x['price_minor']==[9297,9413] and x['refused']==['stale','unavailable','price'],'quote')
    need(all(x[k] is True for k in ('replayed_attach','reused_application_denied','preserved_original_receipt')),
         'duplicate or lost receipt')
    need(re.fullmatch(r'w\d{8}-\d{6}(?:-\d+)?',x['world_id']) and re.fullmatch('[0-9a-f]{64}',x['sha256']),
         'local evidence')
    cross=x['cross']
    need(cross['other']!=x['world_id'] and cross['head']==17 and cross['recovered'] is True
         and cross['archive_flash'] is False and cross['form_flash'] is False,'world isolation')
    need(x['open_ms']>0 and x['form_ms']>0,'timings')


def changes(r):
    bads=[
      ('attach',[]),('receipts',[27,37]),('trace',r['trace'][:7]+[[25,'site_form','publish']]+r['trace'][8:]),
      ('stock_buttons',2),('mounted_buttons',0),('price_minor',[9297,9297]),('refused',[]),
      ('reused_application_denied',False),('preserved_original_receipt',False),('replayed_attach',False),
      ('cross',dict(r['cross'],archive_flash=True)),('bind2',24),
      ('end',dict(r['end'],balance_minor=r['end']['balance_minor']-9413)),
    ]
    for k,value in bads:
        q=copy.deepcopy(r)
        q[k]=value
        try:
            validate(q)
        except ValueError:
            continue
        raise ValueError('undetected changed '+k)
    return len(bads)


def audit(folder,browser_native=False):
    if browser_native:
        records=rows(folder/'live.jsonl')
        sample=[(107991,390),(107992,1440)]
    else:
        records=rows(folder/'first.jsonl')+rows(folder/'independent.jsonl')
        sample=[(107961,390),(107962,1440),(107981,390),(107982,1440)]
    need([(r['seed'],r['width']) for r in records]==sample,'empty or wrong selection')
    mutations=0
    for r in records:
        validate(r,browser_native)
        if not browser_native:
            mutations+=changes(r)
    need(len({r['sha256'] for r in records})==len({r['world_id'] for r in records})==len(sample),'distinct worlds')
    images=json.loads((folder/'screens.json').read_text())
    need(len(images)>=4 and {x.split('-')[0] for x in images}=={'390','1440'},'screens')
    for n,digest in images.items():
        need(re.fullmatch(r'(390|1440)-[0-9a-z-]+\.jpg',n),'frame name')
        data=(folder/'screens'/n).read_bytes()
        need(data.startswith(b'\xff\xd8') and hashlib.sha256(data).hexdigest()==digest,'frame digest')
    return dict(worlds=len(records),events=sum(len(r['trace']) for r in records),
                **({} if browser_native else {'mutations':mutations}),screens=len(images),month='BLOCKED',
                median={k:median(r[k] for r in records) for k in ('open_ms','form_ms')},
                support=['native editor attachment','native browser with read-only #104 server seam' if browser_native
                         else 'resolver adapter still needed','January not accepted'])


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--evidence',type=Path)
    p.add_argument('--browser-native',action='store_true')
    p.add_argument('--month',action='store_true')
    args=p.parse_args()
    folder=args.evidence or HERE/('browser-native-evidence' if args.browser_native else 'native-evidence')
    print(json.dumps(audit(folder,args.browser_native),ensure_ascii=False,indent=2))
    if args.month:
        raise SystemExit(2)
