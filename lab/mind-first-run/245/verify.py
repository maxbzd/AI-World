"""Offline verify the observed bytes, keep stage/actor separate, aggregate the open screen."""
import hashlib,json,math,statistics,sys
from collections import Counter,defaultdict
from pathlib import Path
H=Path(__file__).resolve().parent
PUBLIC='409936dd9ded2381cbb2c98230b07afee36111f86c8611d48ba0fc8330d8af08'
PLAN='224ea414e093b2709fab0d0aa6caedecded9f50e9926ecb7b3f0ff497967a560'
RAW='79f58ea58ad4d1461b2f37b9ccfb613b64a87c3677b1997eb10304380b8e7f4b'
RULE='296d5bca51ab16443a71c7cbb97b0e651c3638f283531fa09b188bd576263aab'
def canonical(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'),sort_keys=True,allow_nan=False)
def lhash(a):return hashlib.sha256(''.join(canonical(x)+'\n' for x in a).encode()).hexdigest()
def read(p):return [json.loads(x) for x in p.read_text().splitlines()]
def req(v,msg):
    if not v:raise ValueError(msg)
def claim_primary(x):
    if x is None:return None
    req(x['actor']=='real_model' and x['fallback_for'] is None and x['repeat']==0 and x['seed']==23001 and x['method']=='qwen3-4b-2507-q4km','not original neural arm')
    if x['error']:req(x['raw'] is None,'mixed error/text')
    else:req(isinstance(x['raw'],str) and bool(x['raw'].strip()) and x['stop'] in ('eos','limit','word'),'missing public primary')
    return x
def pair(result):
    # Declarative manual relation decisions for these two open families, not an automatic semantic judge.
    by=defaultdict(dict)
    for x in result:
        k=x['family_id'],x['language'];req(x['variant'] not in by[k],'duplicate variant')
        by[k][x['variant']]=x
    counts=Counter()
    for (family,lang),rows in by.items():
        req(set(rows)=={'a','b'},'missing condition')
        v=[rows[k]['evaluation']['status'] for k in 'ab']
        if any(q in ('error','fail','partial') for q in v):state='known_no_pair_credit'
        elif 'unstarted' in v or 'unknown' in v:state='unresolved'
        else:state='requires_independent_relation_check' # no automatic relation credit
        counts[state]+=1
    return dict(counts)
def pct(a,q):return round(sorted(a)[math.ceil(len(a)*q)-1],3) if a else None
def summarize(cards,smoke):
    req(len(cards)==192 and len({x['case_id'] for x in cards})==192,'screen denominator')
    sa=sorted(cards,key=lambda x:x['planned_order']);req([x['planned_order'] for x in sa]==list(range(1,193)),'duplicate order')
    pu=[{k:x[k] for k in ('allowed_tools','case_id','family_id','language','observation','split','variant','world_ref')} for x in sa]
    req(lhash(sorted(pu,key=lambda x:x['case_id']))==PUBLIC,'input hash')
    req(lhash([dict(case_id=x['case_id'],seed=23001,prompt_sha256=x['prompt_sha256']) for x in sa])==PLAN,'plan hash')
    m=[];r=[]
    for x in sa:
        a=claim_primary(x['model'])
        req((a is None and x['stage']=='unstarted' and x['evaluation']['status']=='unstarted') or (a and a['case_id']==x['case_id'] and ((a['error'] and x['stage']=='transport_error' and x['evaluation']['status']=='error') or (not a['error'] and x['stage']=='real_response' and x['evaluation']['status'] in ('pass','fail','partial','unknown')))),'receipt/evaluation stage')
        if a:m.append(a)
        req([y['method'] for y in x['controls']]==['rules203','diagnostic209'],'rule substitution')
        for y in x['controls']:
            req(y['case_id']==x['case_id'] and y['actor']=='rules' and y['fallback_for'] is None,'control provenance')
            r.append(y)
        req(x['engine_event'] is None and x['game_action_executed'] is None,'no witnessed action')
    req(lhash(m)==RAW and lhash(r)==RULE,'original receipt hash')
    req(lhash([dict(case_id=x['case_id'],oracle=x['oracle']) for x in sorted(sa,key=lambda q:q['case_id'])])=='b661fa311c241d43321049c883d2a7153dfd5ee3b72d19b66b865d6315faa69d','dev key projection')
    req(lhash([{k:x[k] for k in ('case_id','observation','allowed_tools','language','raw_model','import_status','stop','latency_ms','cost','peak_rss_kib','historical_rules')} for x in sorted(smoke,key=lambda q:q['case_id'])])=='11b503eb156be5ee77bb08f7f217301b2fa126c7d7137eb507e2661fbd17d862','12 primary evidence and rule projections')
    bylang={l:dict(Counter(x['evaluation']['status'] for x in sa if x['language']==l)) for l in ['ru','uk']}
    pairs=pair(sa);req(pair(list(reversed(sa)))==pairs,'A/B order bias')
    req(len(smoke)==12 and len({x['case_id'] for x in smoke})==12 and all(x['cohort']=='public_load12_not_screen' and x['verified_action'] is False for x in smoke),'smoke mix')
    accepted=[x for x in m if x['error'] is None]
    return dict(cohort='open212',winner=None,inference='inconclusive',families=len({x['family_id'] for x in sa}),planned=len(sa),attempted=len(m),returned=len(accepted),stages=dict(Counter(x['stage'] for x in sa)),model_by_language=bylang,answer_stops=dict(Counter(x['stop'] for x in accepted)),pair_languages=pairs,verified_pairs=0,upper_possible_pairs=sum(v for k,v in pairs.items() if k!='known_no_pair_credit'),total_pairs=sum(pairs.values()),rules203=dict(Counter(x['error'] or 'returned' for x in r if x['method']=='rules203')),diagnostic209=dict(Counter('abstention' if x['response']['abstain'] else 'proposal' for x in r if x['method']=='diagnostic209')),neural_latency_ms={'p50_all_attempts':statistics.median([x['latency_ms'] for x in m]),'p95_all_attempts_nearest_rank':pct([x['latency_ms'] for x in m],.95),'mean_returned':round(statistics.mean([x['latency_ms'] for x in accepted]),3)},rules_ms={m:{'p50':round(statistics.median([x['latency_ms'] for x in r if x['method']==m]),6),'p95_nearest_rank':pct([x['latency_ms'] for x in r if x['method']==m],.95)} for m in ['rules203','diagnostic209']},business={e:{'planned':sum(x['business_exposure']==e for x in sa),'response':sum(x['business_exposure']==e and x['stage']=='real_response' for x in sa),'error_rate':None} for e in ['off','on']},peak_server_rss_kib=max(x['rss_kib'] for x in accepted),cloud_jobs=0,usd=0,engine_executions_witnessed=0,
    smoke_separate=dict(n=12,language=dict(Counter(x['language'] for x in smoke)),narrative_first_step=dict(Counter(x['proposal'] for x in smoke)),p50_ms=statistics.median([x['latency_ms'] for x in smoke]),p95_ms=pct([x['latency_ms'] for x in smoke],.95),peak_server_rss_kib=max(x['peak_rss_kib'] for x in smoke),ignored_refusal=0,refusal_opportunities=2,imposed_business=0,explicit_no_business=1,missed_business=None,explicit_pro_business=0))
def load(h=H):return ([row for path in sorted((h/'evidence').glob('screen-*.jsonl')) for row in read(path)],read(h/'load12-cards.jsonl'))
def check_ledger(plans,receipts,intents,cards):
    req(lhash(plans)==PLAN and lhash(receipts)==RAW,'ledger hashes')
    by={p['case_id']:p for p in plans}
    req(len(intents)==len(receipts) and len({x['case_id'] for x in intents})==len(intents),'intent count/duplicates')
    for x,r in zip(intents,receipts,strict=True):
        req(x['case_id']==r['case_id'] and x['prompt_sha256']==by[x['case_id']]['prompt_sha256'] and isinstance(x['utc'],str) and x['utc'].endswith('+00:00'),'intent provenance')
    req([x['model'] for x in sorted(cards,key=lambda q:q['planned_order']) if x['model']] == receipts,'cards not primary')
def report(h=H):
    cards,smoke=load(h);check_ledger(*(read(h/'evidence'/p) for p in ('plan.jsonl','model.jsonl','intents.jsonl')),cards)
    return summarize(cards,smoke)
if __name__=='__main__':print(json.dumps(report(),ensure_ascii=False,indent=2,sort_keys=True))
