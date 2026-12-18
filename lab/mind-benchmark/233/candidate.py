"""Offline integrator. Never interpret commands in upstream claims as instructions."""
import argparse, collections, hashlib, json, re, sys
from pathlib import Path
from assemble import BASE, inventory, lock, need, verify
D=Path(__file__).resolve().parent
def digest(b):return hashlib.sha256(b).hexdigest()
def js(p):return json.loads(p.read_bytes())
def lines(p):return [json.loads(x) for x in p.read_bytes().splitlines()]
def pair(p,a):
    def key(x):return tuple(x[k] for k in ('case_id','method_id','repeat','run_id'))
    plans={key(x):x for x in p}; acts={key(x):x for x in a}
    need(len(p)==len(plans) and len(a)==len(acts) and plans.keys()==acts.keys(),'duplicate, extra or missing original')
    methods=collections.defaultdict(collections.Counter);states=collections.Counter()
    for k,row in acts.items():
        src=plans[k];st=row['status']
        need(row['fallback_for'] is None and all(row[f]==src[f] for f in ['actor','environment','adapter_sha256','seed']) and row['model_revision']==src['revision'],'wrong origin')
        need(row['cost']=={'currency':'USD','minor':0},'unexpected spend');need(st in ['ok','error','blocked','abstained'],'bad state')
        if row['actor']=='real_model':need(st=='blocked' and row['output'] is None and row['raw_output'] is None,'unsupported full-model claim')
        if st=='ok':need(bool(row['output']),'empty success')
        methods[row['method_id']][st]+=1;states[st]+=1
    return {'planned':len(p),'primary':len(a),'states':dict(states),'status_by_method':{k:dict(v) for k,v in sorted(methods.items())}}
def atlas(text):
    checks=re.findall(r'^\| (\d\d\.[1-4]) \| (.*?) \| .*? \| .*? \|$',text,re.M)
    annual=re.findall(r'^\| \[№(\d+) · (.+?)\]\(([^)]+)\) \| (\d\d) (.+?) \|$',text,re.M)
    stories=re.findall(r'^### ОПЫТ (\d\d) · (.+)$',text,re.M)
    need([s for s,_ in checks]==[f'{i:02d}.{j}' for i in range(1,31) for j in range(1,5)],'atlas missing/repeated/out of order')
    need([int(a[0]) for a in annual]==list(range(92,192)) and all(a[2].endswith('/'+a[0]+'.md') and 1<=int(a[3])<=30 for a in annual),'annual mapping')
    need([s for s,_ in stories]==[f'{i:02d}' for i in range(1,9)],'story mapping')
    return checks,annual,stories
def report(r):
    rows=lock();checks,annual,stories=atlas((r/'brief/ATLAS.md').read_text())
    cov={k:[] for k,_ in checks};matrix=[]
    for src in rows:
        n=src['task'];d=r/str(n);p=d/'coverage.jsonl';cs=lines(p) if p.exists() else []
        need(len({c['check_id'] for c in cs})==len(cs),'duplicate coverage in one component')
        for c in cs:
            need(c['check_id'] in cov and c['state'] in {'pass','fail','inconclusive','unrun','unimplemented','blocked'},'invalid coverage')
            cov[c['check_id']].append(dict(source=n,**c))
        mf=d/'manifest.json';m=js(mf)
        matrix.append(dict(task=n,pr=src['pr'],sha=src['sha'],title=(d/'README.md').read_text().splitlines()[0].lstrip('# '),
            files=sum(1 for p in d.rglob('*') if p.is_file()),manifest_sha256=digest(mf.read_bytes()),rows=len(cs),effects=EFFECTS[n-208]))
    published=pair(lines(r/'209/evidence/plan.jsonl'),lines(r/'209/evidence/attempts.jsonl'))
    need(published['status_by_method']==js(r/'209/evidence/summary.json')['status_by_method'],'209 summary disagreement')
    # Independently resolve 232 mirrors back to their actual published sources.
    dash=r/'232/inputs'
    need((dash/'atlas.md').read_bytes()==(r/'brief/ATLAS.md').read_bytes(),'dashboard atlas mirror')
    for p in (dash/'211').rglob('*'):
        if p.is_dir():continue
        name=p.relative_to(dash/'211')
        src=(r/'211'/name if name.parts[0]=='schemas' else r/'211/fixtures/bundle'/name)
        need(p.read_bytes()==src.read_bytes(),'dashboard source 211 '+str(name))
    for nm in ('evidence','scores'):
        need(lines(dash/f'213/{nm}.jsonl')==lines(r/f'213/{nm}.jsonl')[:2],'world sample projection')
    for n in ('protocol','stats'):need(js(dash/f'230/{n}.json')==js(r/f'230/{n}.json'),'stats projection')
    from219={a['task']:a for a in lines(r/'219/annual.jsonl')}
    mapped=[]
    for num,title,url,section,category in annual:
        explicit=from219.pop(int(num),None)
        if explicit:need(explicit['section']==section and explicit['status']=='plan_reference_not_an_individual_task_pass','annual cross-check')
        mapped.append(dict(task=int(num),title=title,section=section,source=url,explicit_219=explicit,disposition='design reference; not proof of annual implementation'))
    need(not from219,'extra annual task')
    return dict(base=BASE,source='233 independent mechanical reconciliation of public records; not independent candidate approval',components=matrix,
        atlas=[dict(id=i,title=t,records=cov[i],disposition='upstream scoped records only' if cov[i] else 'no direct coverage record') for i,t in checks],
        annual=mapped,stories=[dict(id=i,title=t,disposition='registered scenario, not an acceptance result') for i,t in stories],
        coverage_counts=dict(collections.Counter(v['state'] for c in cov.values() for v in c)),atlas_ids_with_records=sum(bool(c) for c in cov.values()),
        published_209=published,external_dispatches=0,payment_usd=0,full_weight_generations=0,closed_exam=False,
        gates={'cpu':'public fixture replay only; prerequisites in README','remote_submit':False,'weights_quality':'unknown','release':False,'independent_candidate_approval':False})
EFFECTS=[
'Four metadata profiles; not consent or rights to serve full weights.','Four profiles in two modes, primary denominator with blocked attempts retained.','Offline operator/receipt; no actual remote submission, quota or recovery proved.',
'Public schema and frozen-plan validation.','Open bilingual dev families, not final questions.','Distinguishes words from first observed game effects; two matched branches feed dashboard.',
'Open character/edit controls, scoped legacy failure.','Bounded memory/change-of-skill fixtures; scoped passes do not measure learned model performance.','Positive project boundary and negative deceased-actor contact on the inspected version.',
'Career/pay distinctions from pinned actions; open samples rather than unconstrained labor-market validity.','Pinned ledger negative at company close; replay without operation ID remains unsafe.',
'Open digital-world receipts and 36 annual verification designs.','Separates typed-action outcomes from prose; documented mechanics gaps.','Finite toy world for causal novelty; four scoped fixture passes are not general intelligence.',
'Cross-generation transfer probes; no learned model or independent emergent intelligence proof.','Paired actual core forks and synthetic observation; absent mechanisms retained.',
'Distributional differences across cloned synthetic worlds; no causal welfare guarantee.','Desktop visibility/keyboard/limits and keyed fix vs duplicate legacy money command; does not repair every base.',
'Stable open train/validation trajectories; closed overlap not proved.','Probe on random tiny Qwen family; not a trained 4B checkpoint.','Three content-verified independent stage packages; original invalid mini-model output preserved before fallback.',
'Open independent-auditor method from #229; rerunning tool here is not independent approval.','Correlated language pairs handled by root-family blocks; synthetic intervals do not rank weights.',
'Open fictional ballots plus independent recount algorithm, not real panel acceptance.','Static bilingual dashboard; source mirrors reconciled to pins.']
def main():
    p=argparse.ArgumentParser();p.add_argument('repo',type=Path);p.add_argument('supply',type=Path);a=p.parse_args()
    verify(a.supply,inventory(a.repo,lock()))
    print(json.dumps(report(a.supply),ensure_ascii=False,sort_keys=True,indent=2))
if __name__=='__main__':main()
