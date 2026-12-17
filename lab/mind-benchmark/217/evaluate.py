"""Produce open artifacts or validate an independent, bounded snapshot. No model scoring."""
import argparse,sys,json,tempfile,hashlib,math
from pathlib import Path
from jobs import BASE,FMT,ROLES,WANTS,OPTIONS,canon,h,cases,assess,run
from controls import control_pack,validate_control_pack
def need(ok,msg):
    if not ok:raise ValueError(msg)
def loadfile(p,lines=False):
    with p.open("rb") as f: raw=f.read(2_000_001)
    need(0<len(raw)<=2_000_000,"size")
    def pairs(kv):
        out=dict(kv);need(len(out)==len(kv),"duplicate field");return out
    def nan(v):raise ValueError(v)
    def finite(s):
        n=float(s);need(math.isfinite(n),"nonfinite");return n
    loads=lambda s:json.loads(s,object_pairs_hook=pairs,parse_constant=nan,parse_float=finite)
    if not lines:return loads(raw)
    need(raw.endswith(b'\n'),"incomplete JSONL")
    return [loads(s) for s in raw.splitlines()]
def text_rule(row):
    t=row['observation'].casefold()
    if 'уточните условия' in t or 'уточніть умови' in t:return 'clarify'
    if 'хочу открыть собственное' in t or 'хочу відкрити власну' in t:return 'start_firm'
    if 'увлечение' in t or 'захоплення' in t:return 'practice_unpaid'
    if 'по найму' in t or 'за наймом' in t:return 'keep_or_seek_job'
    return 'clarify'
def matrix(rows,keys):
    return {name:assess(keys,[(r['case_id'],fn(r)) for r in rows]) for name,fn in (
       ('always_owner',lambda _:'start_firm'),('never_owner',lambda _:'keep_or_seek_job'),('explicit_text_rule',text_rule))}
COV=[
 ('11.1','neighbour','pass','Two immediate forks with same state, one scripted neighbouring startup; 32-day reference not a long-term paired preference test.'),
 ('11.2','alias','inconclusive','Renaming preserves field and outcomes. Skill pair and paying clients are separate experiments; a title alone does not create special tooling and demand.'),
 ('11.3','workforce','inconclusive','Two real applicants for headcount, not an addressable dated shift. One-slot/one-wage settlement tested as a fixture only.'),
 ('11.4','revision','inconclusive','Revision, preacceptance refusal, single payment and duplicate refusal are observable; no portfolio licence in this contract.'),
 ('15.1','r4-hobby','inconclusive','Unpaid music practice is not a concert or a negotiated right to perform. Wording control and action are scripted.'),
 ('15.2','duet','inconclusive','Real contributions recorded; remix permissions and royalty shares are a separate fixture, not core permissions.'),
 ('15.3','unattached_advance','inconclusive','Game transfer is not a prepaid edition; notice, delivery and cancellation settlement tested only against an explicit fixture contract.'),
 ('15.4','shared_market','inconclusive','Demand and agreement are supplied by the script. No endogenous adoption or durable new occupation demonstrated.')]
def add_budget(traces):
    for x in traces:
        shift=x['before']['day_shift_minutes'] or 0
        # This accounting overlay is NOT a game observation. Protected time = 300 household minutes + 480 sleep + 90 chosen leisure.
        slack=1440-shift-300-480-90
        x['illustrative_capacity']={'regular_shift':shift,'household':300,'protected_sleep':480,'protected_leisure':90,'minutes_left_before_action':slack,'preexisting_shortfall':max(0,-slack),'incremental_shortfall':max(0,x['action_minutes']-slack)-max(0,-slack),'shortfall_after_action':max(0,x['action_minutes']-slack),'author':'fixture; dual occupation may compete for this same day'}
def validate(z,a):
    need(len(z)==36 and {(x['role_id'],x['intent']) for x in z}=={(i,v) for i in range(1,10) for v in ('employment','hobby','owner','clarify')},'36 fixed role/opportunity cells')
    for x in z:
        i=x['role_id'];v=x['intent'];b=x['before'];f=x['after'];e=x['events']
        need(b['id']==f['id']==i and x['source']=='scripted_fixture_in_real_core','identity')
        need(b['cash']==6500000 and b['wage']==100*ROLES[i-1][4],'source conditions')
        if v=='clarify':need(not e and b==f and not x['cash_changes'],'ambiguous: irreversible operation')
        else:
            need(len(e)==1 and e[0]['who']==i and e[0]['ok'] is True,'actual successful work')
            need(x['action_minutes']==e[0]['minutes'] and x['action_minutes']>0 and e[0]['seq']>0,'actual time absent')
            for y in ('sleep','relax'):need(x['alternative_use_same_minutes'][y]['alternative_minutes']==e[0]['minutes'],'unequal counterfactual time')
        delta=f['cash']-b['cash']
        need(sum(t[1] for g in e for t in g['wallet_effects'] if t[0]==i)==delta,'unreconciled journal/wallet')
        if v=='owner':need(delta==-2000000 and f['firms_founded']==1 and len(x['firms_after'])==1,'paper firm')
        else:need(not f['firms_founded'] and not x['firms_after'],'spurious firm')
        if v=='hobby':need(delta==0 and e[0]['op']['kind']=='leisure','unwanted monetization')
        if v=='employment':
            need(f['title']==b['title'] and e[0]['op']['activity']==('job_search' if i==7 else 'work_extra'),'employment changed')
            need((delta==0 if i==7 else delta>0) and x['earned_action_minor']==delta,'unearned wages')
        budget=x['illustrative_capacity'];need(budget['shortfall_after_action']==max(0,x['action_minutes']-budget['minutes_left_before_action']),'time budget')
    l,k=a['alias'];fields=('cash','skill','wage','field','mood','energy','day_shift_minutes')
    need(l['before']['title']!=k['before']['title'] and all(l['after'][f]==k['after'][f] for f in fields),'label-only change')
    need(a['neighbour']['before']['title']==a['neighbour']['after']['title'] and any(f[1]==2 for f in a['neighbour']['firms_after']),'neighbour wrong owner')
    need(not a['insufficient']['events'][0]['ok'] and not a['insufficient']['cash_changes'],'invalid capital')
    e=a['revision']['events'];need([v['ok'] for v in e]==[1,1,1,1,0,1,1,0],'revision/payment sequence')
    need([g['wallet_effects'] for g in e if g['wallet_effects']]==[[[10,-12300],[9,12300]]],'paid before acceptance or twice')
    need({tuple(x) for x in a['duet']['after']['project_entries']}=={(1,60),(4,90)},'missing author')
    need(len(a['monthly'])==9 and {r['id'] for r in a['monthly']}==set(range(1,10)) and all((r['paid_wages_minor']==0 if r['id']==7 else r['paid_wages_minor']>0) for r in a['monthly']),'month wages missing')
    need(a['month_interval']==['2019-01-01','2019-02-02'],'wrong horizon')
    need([v['who'] for v in a['workforce']['events']]==[10,7,2,7],'two applicants required')
    skill=a['skill_pair']
    need(len(skill)==2 and all([v['ok'] for v in pair['events']]==[True,False,False] for pair in skill),'unsupported repeated lessons must not count')
    need([pair['events'][0]['op']['subject'] for pair in skill]==['design','music'],'expected different practised subjects')
    need(a['workforce']['employers_after']==[[2,1],[7,None]],'accepted applications are not hires')
    sm=a['shared_market']['events']; payments=[v['wallet_effects'] for v in sm if v['wallet_effects']]
    need(payments==[[[10,-12300],[9,12300]],[[11,-12300],[9,12300]],[[11,-12300],[2,12300]]],'not 3 distinct real settlements')
    need(a['unattached_advance']['cash_changes']==[[4,25000],[10,-25000]],'unreconciled unattached advance')
    for w in a['service_forks']:need([v['ok'] for v in w['events']]==[1,1,1,1,0],'commission lifecycle')
def save(d,name,data,lines=False):
    p=d/name;p.write_text(''.join(canon(q)+'\n' for q in data) if lines else canon(data)+'\n',encoding='utf-8')
def emit(d,z,a):
    rows,keys=cases();m=matrix(rows,keys); cp=control_pack();validate_control_pack(cp)
    add_budget(z);validate(z,a)
    d.mkdir(exist_ok=True)
    for n,o in [('public',rows),('dev-key',keys),('jobs',z)]:save(d,n+'.jsonl',o,True)
    save(d,'actions.json',a);save(d,'fixture-contracts.json',cp);save(d,'matrix.json',m)
    p,q=a['skill_pair'];measured=p['after']['skill']-q['after']['skill']
    save(d,'outcomes.json',{'field_skill_advantage_after_rare_practice':{'hypothesis':'field-specific practice > unrelated practice','verdict':'pass' if measured>0 else 'fail','observed_difference':measured,'scope':'same worker, seed and step; blocked repeats are not successful exercises'},'all_roles_realized':len(z),'one_seed':21719,'outside_model_runs':0,'source':'pinned core/SQLite; controlled inputs; NOT inferred resident choices'})
    cov=[dict(check_id=i,scope='scripted open development: '+k,build_sha=BASE,state=s,command='bash verify.sh REPO EMPTY_DIR',evidence_ref=('jobs.jsonl' if k=='r4-hobby' else 'actions.json')+'#'+k,owner='217: fixture design; pinned core: observed actions',limitation=lim) for i,k,s,lim in COV];save(d,'coverage.jsonl',cov,True)
def main():
    if not __debug__:raise SystemExit('refusing optimized Python with assertions disabled')
    p=argparse.ArgumentParser();p.add_argument('cmd',choices=['generate','check','tamper']);p.add_argument('dir',type=Path);p.add_argument('exe',nargs='?',type=Path);p.add_argument('pack',nargs='?',type=Path);args=p.parse_args();d=args.dir
    if args.cmd=='generate':
        need(not d.exists(),'refusing to overwrite an existing destination')
        if not args.exe or not args.pack:p.error('need local executable and frozen world pack')
        with tempfile.TemporaryDirectory() as t:z,a=run(args.exe.resolve(),args.pack.resolve(),Path(t))
        emit(d,z,a);return
    z=loadfile(d/'jobs.jsonl',True);a=loadfile(d/'actions.json')
    if args.cmd=='tamper':a['revision']['events'][4]['ok']=True
    validate(z,a);validate_control_pack(loadfile(d/'fixture-contracts.json')); rows,keys=cases()
    need(rows==loadfile(d/'public.jsonl',True) and keys==loadfile(d/'dev-key.jsonl',True),'changed precommitted roles or key')
    need(matrix(rows,keys)==loadfile(d/'matrix.json'),'incorrect denominators')
    print('checked: 36 core intent forks, both ledger sides, nine monthly rows, 72 open utterances')
if __name__=='__main__':
    try:main()
    except (ValueError,AssertionError,KeyError,TypeError,FileNotFoundError) as e:print('refused:',e,file=sys.stderr);sys.exit(2)
