"""Independent structural cross-check using exact №211; no ratings or jobs."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
from run import planned,cases,profiles,canonical,BASE
def load211(inputs):
    f=Path(inputs)/'211/bench211.py'
    if hashlib.sha256(f.read_bytes()).hexdigest()!='8db425ef6a55ef1eae327d39fd5d5c5e209457e055c53c7ec741dba1bad18223':raise ValueError('№211 changed')
    h=hashlib.sha256()
    for sch in sorted((f.parent/'schemas').glob('*.json')):h.update(sch.name.encode()+b'\0'+sch.read_bytes())
    if h.hexdigest()!='ede80d7261b2092672837de110d9e3ee3ed682b1344d4569083e707d24015ecb':raise ValueError('№211 schema set changed')
    s=importlib.util.spec_from_file_location('bench211',f);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def audit(inputs,out):
    m=load211(inputs); ps=profiles(inputs)
    d={k:[] for k in ('public','dev-key','worlds','attempts','plan','coverage','scores')}
    for k in ('public','attempts','plan'):d[k]=m.rows(k,(out/(k+'.jsonl')).read_bytes())
    if d['public']!=cases() or d['plan']!=planned(ps,cases()):raise ValueError('changed independent plan or public input')
    d['worlds']=[dict(world_id='synthetic-open',parent_id=None,engine_sha=BASE,random_streams=['not-executed'],intervention='none',before='not-run',after='not-run',event_refs=[],horizon='0 days',resources=[])]
    j=m.join(d)
    if j['missing']!=0:raise ValueError('missing attempts')
    observed=[json.loads(line) for line in (out/'tokenization.jsonl').read_text().splitlines()]
    originals={(x['case_id'],x['method_id']):x for x in d['attempts'] if x['fallback_for'] is None and x['actor']=='real_model'}
    if len(observed)!=len(originals) or {(x['case_id'],x['method_id']) for x in observed}!=set(originals):raise ValueError('unmatched traces')
    by={r['case_id']:r for r in d['public']}
    for t in observed:
        r=by[t['case_id']]
        expected=hashlib.sha256(canonical({k:r[k] for k in ('observation','allowed_tools')}).encode()).hexdigest()
        if t['input_sha256']!=expected:raise ValueError('wrong visible input')
        if bool(t['blocker'])!=(originals[t['case_id'],t['method_id']]['status']=='blocked'):raise ValueError('inconsistent preflight status')
    return m,d,j
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('inputs',type=Path);ap.add_argument('out',type=Path);a=ap.parse_args();print(canonical(audit(a.inputs,a.out)[2]))
