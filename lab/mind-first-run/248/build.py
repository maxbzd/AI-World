"""Build an offline report from explicitly pinned *published* synthetic inputs; never generate."""
from pathlib import Path
from collections import Counter
import sys,json,hashlib,subprocess,argparse
D=Path(__file__).resolve().parent
def check(x,why):
    if not x: raise ValueError(why)
def unique(rows):
    out={}
    for x in rows:
        k=x['case_id']; check(k not in out,'duplicate case ID');out[k]=x
    return out
def jsonbytes(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
def sha(b): return hashlib.sha256(b).hexdigest()
def gather(loc=None,repo='.'):
    lock=json.loads((D/'source-lock.json').read_text()); src={}
    for k,blob in lock['blobs'].items():
        n,p=k.split('/',1)
        b=((Path(loc[n])/p).read_bytes() if loc else subprocess.check_output(['git','-C',str(repo),'show',lock['revs'][n]['sha']+':lab/mind-first-run/'+k]))
        check(hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==blob,'pinned Git blob '+k)
        src[k]=([json.loads(row) for row in b.splitlines()] if p.endswith('.jsonl') else json.loads(b))
    return src
def build(src):
    def a(k):return src['234/'+k]
    def b(k):return src['245/'+k]
    info=b('evidence-index.json');replay=a('evidence/replay.json')
    revs=json.loads((D/'source-lock.json').read_text())['revs']
    w=info['weight'];check(w['type']=='Q4_K_M' and w['weight_sha256']=='3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597','weight identity')
    qlock=a('snapshot-lock.json')[w['quant_origin']];check(qlock['revision']==w['quant_revision'] and any((x.get('lfs') or {}).get('sha256')==w['weight_sha256'] for x in qlock['files']),'weight source')
    check(info['historical_input_final_sha']==revs['234']['sha'] and not replay['counted_as_primary'] and replay['primary_raw_sequence_sha256']==replay['replay_raw_sequence_sha256'],'separate replay')
    plan=unique(a('evidence/plan.jsonl'));att=unique(a('evidence/attempts.jsonl'));trace=unique(a('evidence/trace.jsonl'));pub=unique(a('public.jsonl'));cards=unique(b('load12-cards.jsonl'))
    check(len(plan)==12 and all(set(x)==set(plan) for x in [att,trace,pub,cards]),'primary IDs')
    primary=[];opened=[];cost_minor=0
    for k,p in plan.items():
        x,t,u,c=att[k],trace[k],pub[k],cards[k]
        check(x['actor']==p['actor']=='real_model' and x['repeat']==p['repeat']==0 and x['model_revision']==p['revision']==w['quant_revision'] and x['method_id']==p['method_id'] and x['run_id']==p['run_id'] and x['seed']==p['seed'] and x['environment']==p['environment']=='lab' and x['fallback_for'] is None,'primary provenance')
        check(x['raw_output']==c['raw_model'] and x['raw_output'].strip() and c['stop']==t['stop'] and u['observation']==c['observation'] and x['event_refs']==[] and c['verified_action'] is False,'independent primary evidence')
        check(x['cost']==c['cost'] and x['cost']['currency']=='USD' and type(x['cost']['minor']) is int and x['cost']['minor']>=0,'primary cost')
        cost_minor+=x['cost']['minor']
        primary.append(dict(id=k,lang=u['language'],obs=u['observation'],text=x['raw_output'],stage='real',stop=t['stop'],reason=c['reason'],grade=c['proposal'],fail=c['proposal']!='feasible',tokens=t['predicted_tokens'],ms=x['latency_ms'],error=None,rule=(c['historical_rules'][0]['output'] or {}).get('first_step') or c['historical_rules'][0]['status'],diag=c['historical_rules'][1]['output']['first_step']))
    op=unique(b('evidence/plan.jsonl')); raw=unique(b('evidence/model.jsonl'));intent=unique(b('evidence/intents.jsonl'));screen=unique([r for k in sorted(src) if k.startswith('245/evidence/screen-') for r in src[k]])
    check(len(op)==192 and set(raw)==set(intent)<=set(op)==set(screen),'open IDs/intents')
    for i,(k,p) in enumerate(op.items(),1):
        r=screen[k]; m=raw.get(k); check(r['planned_order']==i and p['prompt_sha256']==r['prompt_sha256'] and r['cohort']=='open212' and r['engine_event'] is None and r['game_action_executed'] is None,'open plan or game evidence')
        check(r['model']==m,'separate inference log');controls=r['controls']
        check(len(controls)==2 and all(c['actor']=='rules' and c['case_id']==k for c in controls) and [c['method'] for c in controls]==['rules203','diagnostic209'],'control source')
        if m:
            check(m['actor']=='real_model' and m['repeat']==0 and m['fallback_for'] is None and m['method']=='qwen3-4b-2507-q4km' and m['seed']==p['seed'] and intent[k]['prompt_sha256']==p['prompt_sha256'],'model source or repeat')
            check((bool(m['raw'] and m['raw'].strip()) and not m['error']) or (m['raw'] is None and bool(m['error'])),'ambiguous output')
        stage='unstarted' if m is None else 'error' if m['error'] else 'real'
        check(r['stage']==dict(unstarted='unstarted',error='transport_error',real='real_response')[stage],'stage disagrees')
        g=r.get('evaluation') or {}
        opened.append(dict(id=k,lang=r['language'],obs=r['observation'],text=m and m['raw'],stage=stage,stop=m and m['stop'],reason=g.get('reason'),grade=g.get('status'),fail=stage=='real' and g.get('status') not in ('pass','unknown'),tokens=m and m['tokens'],ms=m and m['latency_ms'],error=m and m['error'],rule=controls[0]['error'],diag=controls[1]['response']['first_step'],family=r['family_id'],variant=r['variant']))
    count=Counter(r['stage'] for r in opened)
    check(count==Counter({'real':8,'error':1,'unstarted':183}),'open independently recounted vs frozen cut')
    check(cost_minor==0 and b('elapsed.json')['cost_usd']==info['charged_usd']==replay['usd']==0 and info['external_jobs']==0,'external cost not verified')
    check(len(set(x['family'] for x in opened))==48,'families')
    return dict(schema='ai-world.248.v1',source='published-synthetic-cpu',revs=revs,primary=primary,open=opened,weight=w,replay=replay['same_raw_outputs'],cost_minor=cost_minor,status=json.loads((D/'status.json').read_text()))
def render(data):
    body=jsonbytes(data).decode().replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    return ((D/'shell.html').read_text().replace('/*STYLE*/',(D/'style.css').read_text()).replace('/*JS*/',(D/'app.js').read_text()).replace('%%DIGEST%%',sha(body.encode())).replace('%%DATA%%',body))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--repo',default='.');p.add_argument('--inputs',nargs=2,metavar=('DIR234','DIR245'));p.add_argument('--output',type=Path,default=D/'index.html');args=p.parse_args()
    payload=build(gather(dict(zip(['234','245'],args.inputs)) if args.inputs else None,args.repo))
    args.output.write_text(render(payload));print('primary',len(payload['primary']),'open',len(payload['open']),Counter(x['stage'] for x in payload['open']),'sha256',sha(args.output.read_bytes()))
