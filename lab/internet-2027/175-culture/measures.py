"""Read the measurements rather than estimate them; supplementary summary for the report."""
from pathlib import Path
import json,sys,collections
root=Path(sys.argv[1])
def lines(name):return [json.loads(l) for l in (root/name).read_text().splitlines() if l.strip()]
p=[w for w in lines('classifiers.jsonl') if '175001' not in w['world']]
r={w['world']:w['supported'] for w in lines('recount.jsonl')}
s={w['seed']:w for w in lines('held.jsonl' if (root/'held.jsonl').exists() else 'families.jsonl')}
out={}; counts={}
for k in ['repeated','shared_group','group_any_time']:
    c=collections.Counter(('TP' if v[k] else 'FN') if v['trace_supported'] else ('FP' if v[k] else 'TN') for w in p for v in w['pairs'])
    counts[k]=dict(c)
out["heldout_pair_controls"]=counts;out["heldout_pairs"]=sum(len(w['pairs']) for w in p)
all_recs=[]; offspring=shared=0; cont=0
for w in p:
    seed=int(w['world'].split('.')[0]);e=s[seed];rootseq={v['root'] for v in e['origins']}
    aa=[a for a in r[w['world']] if a['root'] in rootseq];all_recs+=aa
    offspring+=sum((a['actor'],a['founder']) in ((2,1),(5,4)) and a['at']>e['founder_departure'] for a in aa)
    cont+=sum(a['from_actor'] not in [1,4] for a in aa)
    shared+=sum(v['shared_group'] and v['trace_supported'] for v in w['pairs'])
out.update(heldout_founder_root_adoptions=len(all_recs),direct_children_after_departure=offspring,via_successor=cont,changed_register=sum(a['old']!=a['new'] for a in all_recs),by_channel=dict(collections.Counter(a['via'] for a in all_recs)))
for name in ['public-fresh.jsonl','native-reading.jsonl','api-fresh.json','server-api.json']:
    if (root/name).exists():
        if name.endswith('.jsonl'):
            out[name]=[{k:(len(v) if isinstance(v,list) else v) for k,v in w.items()} for w in lines(name)]
        else:out[name]=json.loads((root/name).read_text())
print(json.dumps(out,indent=2,ensure_ascii=False))
