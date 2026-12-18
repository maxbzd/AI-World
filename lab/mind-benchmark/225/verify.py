"""Verify submitted evidence independently of UI screenshots, with intentionally invalid variants."""
import argparse,base64,copy,hashlib,json,re,sys
from pathlib import Path
base='ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3'
def strict(s):
    def unique(pairs):
        d={}
        for k,v in pairs:
            if k in d:raise ValueError('duplicate '+k)
            d[k]=v
        return d
    def nan(v):raise ValueError(v)
    return json.loads(s,object_pairs_hook=unique,parse_constant=nan)
def need(ok,msg):
    if not ok:raise ValueError(msg)
def content(x,chron,rows,fixes):
    need(x['build_sha']==base and x['human_participants']==0 and not x['real_asr'] and not x['windows_tested'] and x['external_model_calls']==0,'invalid scope')
    c=x['checks'];need(c['negative_duplicate_oracle']=='caught','wrong oracle');m=c['legacy_money'];delta=m['after_replay_minor']-m['before_minor']
    need(m['after_one_minor']-m['before_minor']==1337 and delta==2674 and m['state']=='fail','hidden duplicate payment')
    need(c['copy_isolation']['unchanged_original_journal_sha256']=='2999fb1e3c447bf3d0e4a406aea3cef1182d3337bc8cb02976a57ee7be175808','original journal altered')
    a=c['month_arms']
    need([(a[k]['elapsed_game_minutes'],a[k]['event_rows'],a[k]['event_kinds'].get('god',0)) for k in ('untreated','treated')]==[(44640,149,0),(44640,144,1)],'unexpected monthly branches')
    need(chron['weeks']['A']!=chron['weeks']['B'] and all(len(chron['weeks'][k])==5 and any(chron['weeks'][k]) for k in ['A','B']),'empty/duplicate chronicles')
    expected={f'{n}.{i}' for n in (26,27,28,30) for i in range(1,5)}
    need(len(rows)==len(expected) and {r['check_id'] for r in rows}==expected and all(r['build_sha']==base and r['limitation'] for r in rows),'incomplete coverage/limitations')
    need(all(r['state']!='pass' for r in rows if r['check_id'] in ('26.1','26.3','27.2','27.3','27.4','28.1','28.4','30.3','30.4')),'unsupported human/platform claims')
    need(len(fixes['cases'])==11 and all('observed' in v for v in fixes['cases']),'missing pinned module tests')
def joint(j):
    need((j['same_key_actual_delta_minor'], j['distinct_confirmed_delta_minor'],j['journal_confirmed_operations'])==(1337,2674,2) and j['marked_replay_same_seq'] and not j['foreign_copy_changed'],'joint ledger failure')
    need((j['foreign_mutation_http'],j['late_read_http'],j['stale_here_http'],j['stale_here_error'])==(412,412,412,'stale_god_confirmation'),'joint isolation failure')
def run(path,mutant=False):
    read=lambda k:strict((path/k).read_text())
    m=read('manifest.json');ux=read('ux.json');chron=read('chronicles.json');rows=[strict(l) for l in (path/'coverage.jsonl').read_text().splitlines()];fix=read('fixes.json')
    if mutant:ux['checks']['legacy_money']['state']='pass'
    content(ux,chron,rows,fix);joint(read('joint.json'))
    data=(path/'captures.html').read_text()
    pics=re.findall(r'src="data:image/webp;base64,([A-Za-z0-9+/=]+)"',data);need(0<len(pics)==len(ux['captures']),'missing capture')
    for pic,meta in zip(pics,ux['captures']):
        b=base64.b64decode(pic,validate=True);need(b[:4]==b'RIFF' and b[8:12]==b'WEBP' and hashlib.sha256(b).hexdigest()==meta['sha256'],'screenshot integrity')
    rerun=read('clean-repeat.json');citypic=rerun['actual_city_image']
    need(rerun['city']['screenshot_saved'] and rerun['month_arms_match'] and rerun['joint_json_byte_identical'],'missing independent repeat')
    pix=re.findall(r'src="data:image/webp;base64,([A-Za-z0-9+/=]+)"',(path/'clean-city.html').read_text())
    need(len(pix)==1 and hashlib.sha256(base64.b64decode(pix[0],validate=True)).hexdigest()==citypic['sha256'],'clean city capture integrity')
    names={f.name for f in path.iterdir() if f.is_file() and f.name!='manifest.json'}
    need({r['path'] for r in m['files']}==names and len(m['files'])==len(names),'manifest inventory')
    for row in m['files']:
        b=(path/row['path']).read_bytes();need(len(b)==row['bytes'] and hashlib.sha256(b).hexdigest()==row['sha256'],'manifest '+row['path'])
    print('16 coverage rows; 11 pinned UI controls; real-world-copy results; image hash and inventory checks OK')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('path',nargs='?',type=Path,default=Path(__file__).parent);p.add_argument('--corrupt',action='store_true');a=p.parse_args()
    try:run(a.path,a.corrupt)
    except (KeyError,ValueError) as e:print('REJECTED:',e,file=sys.stderr);sys.exit(2)
