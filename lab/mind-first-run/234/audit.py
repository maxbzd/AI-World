"""Offline recheck of immutable public evidence, plus optional authoritative #211 validation."""
from collections import Counter
import argparse, importlib.util, json
from pathlib import Path
from run import HERE,BASE,QUANT,RUN_ID,REFS,PUBLIC,canonical,sh,filehash,rows,load,prompt,planned,classify,record
def audit(d,validator=None):
    e=d/'evidence';obs=rows(d/'public.jsonl');refs=load((d/'refs209.json').read_text())
    if filehash(d/'public.jsonl')!=PUBLIC or filehash(d/'refs209.json')!=REFS:raise ValueError('pinned reference')
    if len(obs)!=12 or len(refs)!=12:raise ValueError('denominator')
    plan,at,tr=[rows(e/n) for n in ('plan.jsonl','attempts.jsonl','trace.jsonl')]
    if plan!=[planned(r) for r in obs] or len(at)!=12 or len(tr)!=12:raise ValueError('plan/original count')
    ctr=Counter()
    for r,f,p,a,t in zip(obs,refs,plan,at,tr):
        prompt(r,f)
        if t['case_id']!=r['case_id'] or t['input_tokens']!=f['tokens'] or not (0<t['predicted_tokens']<=96) or t['timings']['predicted_n']!=t['predicted_tokens']:raise ValueError('input/output trace')
        if t['stop'] not in ('eos','word','limit') or not isinstance(a['raw_output'],str):raise ValueError('not an observed text')
        status,raw,v=classify(a['raw_output'],t['stop'])
        if record(p,status,raw,v,a['latency_ms'])!=a:raise ValueError('record provenance, completion or status')
        if a['latency_ms']<=0 or t['server_peak_rss_kib']<=0:raise ValueError('missing resources')
        ctr[r['language']]+=1
    summ=load((e/'summary.json').read_text())
    if ctr!={'ru':6,'uk':6} or sum(t['predicted_tokens'] for t in tr)!=summ['generated_tokens'] or abs(sum(x['latency_ms'] for x in at)-summ['sum_request_wall_ms'])>.001:raise ValueError('aggregate mismatch')
    for lang in ctr:
        ix=[i for i,r in enumerate(obs) if r['language']==lang];ag=summ['languages'][lang]
        if Counter(at[i]['status'] for i in ix)!=ag['strict_211'] or sum(bool(at[i]['raw_output']) for i in ix)!=ag['raw_nonempty'] or sum(tr[i]['predicted_tokens'] for i in ix)!=ag['tokens']:raise ValueError('language aggregate mismatch')
    mf=d/'manifest.json'
    if mf.exists():
        for n,h in load(mf.read_text())['sha256'].items():
            if filehash(d/n)!=h:raise ValueError('manifest mismatch: '+n)
    res={'real_primary_texts':len(at),'generated_tokens':summ['generated_tokens'],'events':0,'quality_score':None}
    if validator:
        if filehash(validator)!='8db425ef6a55ef1eae327d39fd5d5c5e209457e055c53c7ec741dba1bad18223':raise ValueError('wrong #211 verifier')
        expected={'attempts':'87ae733ea8c2ccd8eb3b877eadc5b79f5224384ec9fdcdea3a43f5a857a35902','plan':'fbd88909b677b477631d03bd69613076578354e3e2da9e461f60a5bd4ecbe987','public':'2e374c10b0765ee2c86392233c6c467adfd6161c85015ebf289f7ddec6abe7d4','worlds':'a1f304aa9898c57c0da380330c68151ff1601ed54177a633a64e56c67a8628be'}
        if any(filehash(validator.parent/'schemas'/(n+'.json'))!=h for n,h in expected.items()):raise ValueError('wrong #211 schema')
        spec=importlib.util.spec_from_file_location('bench211',validator);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        b={k:[] for k in mod.NAMES}
        for name,fp in [('attempts',e/'attempts.jsonl'),('plan',e/'plan.jsonl'),('public',d/'public.jsonl'),('worlds',e/'worlds.jsonl')]:b[name]=mod.rows(name,fp.read_bytes())
        res['pinned_211']=mod.join(b)
    return res
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--validator',type=Path);a=ap.parse_args();print(json.dumps(audit(HERE,a.validator),indent=2))
