"""Independent reader: recompute counters and audit the shipped HTML against frozen inputs."""
import argparse,collections,json,math,re,sys
from pathlib import Path
P=Path(__file__).resolve().parent
def rows(path):
    return list(map(json.loads,(P/path).read_text().splitlines()))
def require(condition,label):
    if not condition:raise ValueError(label)
def run(mutate=False):
    h=(P/'index.html').read_text()
    d=json.loads(re.search('<script type="application/json" id="payload">(.*?)</script>',h,re.S)[1])
    t={k:rows(f'inputs/211/{k}.jsonl') for k in ['public','plan','attempts','scores','coverage','worlds']}
    if mutate:d['report']['tables']['plan'].pop()
    require(d['report']['tables']==t,'published plan/table differs from pinned source')
    sk=lambda a:(a['run_id'],a['case_id'],a['method_id'],a['repeat'])
    planned={sk(a) for a in t['plan']};orig={sk(a):a for a in t['attempts'] if a['fallback_for'] is None}
    missing=len(planned-orig.keys());err=sum(v['status'] not in ('ok','abstained') for v in orig.values())
    costs=collections.Counter()
    for a in t['attempts']:costs[a['cost']['currency']]+=a['cost']['minor']
    scores={sk(s):s for s in t['scores']}
    journal=dict(planned=len(planned),originals=len(orig),missing=missing,pass_n=sum(s['pass'] for s in scores.values()),unscored=len(planned-scores.keys()),errors=err,missing_or_error_pct=(err+missing)*100/len(planned),reserves=len(t['attempts'])-len(orig),cost_minor=dict(costs))
    require(journal=={'planned':2,'originals':1,'missing':1,'pass_n':1,'unscored':1,'errors':0,'missing_or_error_pct':50.0,'reserves':0,'cost_minor':{'USD':0}},'open fixture tally')
    source=(P/'inputs/atlas.md').read_text()
    require(re.findall(r'^\| (\d\d\.\d) \|',source,re.M)==[v['id'] for v in d['atlas']] and len(d['atlas'])==120,'atlas')
    require(re.findall(r'^### ОПЫТ (\d\d) ·',source,re.M)==[v['id'] for v in d['stories']] and len(d['stories'])==8,'stories')
    s=json.loads((P/'inputs/230/stats.json').read_text());ex=s['example']
    require(d['interval']==ex['primary'] and d['arms']==ex['arms'] and d['guards']==ex['guards'] and d['methods']==json.loads((P/'inputs/230/protocol.json').read_text())['methods'],'interval/method projections')
    z=d['interval'];half=math.sqrt(2*math.log(2*s['K']/s['alpha'])/z['effective_blocks'])
    require(all(abs(x-y)<1e-12 for x,y in zip(z['ci'],(z['difference']-half,z['difference']+half))) and z['ci'][0]<0<z['ci'][1], 'cluster interval')
    notes=[]
    for pair,ev,sc in zip(d['branches'],rows('inputs/213/evidence.jsonl'),rows('inputs/213/scores.jsonl'),strict=True):
        for which in ('before','after'):ev[which]['digest']=str(ev[which]['digest'])
        require(pair=={'evidence':ev,'score':sc},'pair projection')
        notes.append([ev['control'],len(ev['events']),ev['before']['actors'][1]['received'],ev['after']['actors'][1]['received'],sc['pass']])
    require(notes==[['claim-only',0,0,0,False],['route-1',1,0,1,True]],'paired ledger')
    print(json.dumps({'journal':journal,'atlas_rows':120,'open_coverage_records':len(t['coverage']),'stories':8,'paired_controls':notes,'synthetic_interval_pp':[round(x*100,2) for x in [z['difference'],*z['ci']]],'root_blocks':z['n_root_blocks'],'model_runs_by_232':0,'winner':None},ensure_ascii=False,indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--negative-control',action='store_true')
    try:run(p.parse_args().negative_control)
    except (ValueError,KeyError,TypeError) as e: print('Rejected:',e,file=sys.stderr);sys.exit(2)
