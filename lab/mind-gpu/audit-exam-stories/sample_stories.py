"""Select a fixed public story sample and count diversity without labels.
Usage: python3 -B sample.py /path/to/open/stories.jsonl
Does not read any files apart from the one explicitly named public corpus."""
import argparse
import collections
import hashlib
import itertools
import json
import re
import unicodedata
from pathlib import Path
PREFIX='independent-aiworld-stories-v1:'
def rank(key):
    return hashlib.sha256((PREFIX+key).encode()).digest(),key
def normalize(value):
    return ' '.join(re.findall(r'\w+',unicodedata.normalize('NFKC',value).casefold()))
def metadata(path):
    with path.open(encoding='utf8') as src:
        for line in src:
            row=json.loads(line)
            # No gold fields or observations are used to pick samples.
            yield {f:row[f] for f in ('id','origin','language','domain','mechanism','graph')}
def audit(rows):
    ids=set()
    origins=collections.defaultdict(list)
    strata=collections.defaultdict(set)
    domains=collections.Counter()
    triples=collections.defaultdict(set)
    pairs=collections.defaultdict(set)
    for row in rows:
        case,origin,lang,dm,m,g=(row[k] for k in ('id','origin','language','domain','mechanism','graph'))
        if (origin,lang) in ids or not all(isinstance(v,str) and v for v in (case,origin,lang,dm,m)):
            raise ValueError('duplicate or invalid story-language record')
        if not isinstance(g,list) or len(g)!=3 or not all(isinstance(x,str) and x for x in g):
            raise ValueError('invalid graph')
        ids.add((origin,lang))
        origins[origin].append((case,lang))
        strata[m].add(origin)
        domains[dm]+=1
        triples[tuple(g)].add(origin)
        for pos in itertools.combinations(range(len(g)),2):
            pairs[(pos,tuple(g[i] for i in pos))].add(origin)
    selected=set()
    for origin_ids in strata.values():
        selected.update(sorted(origin_ids,key=rank)[:4])
    return dict(rows=len(ids), independent_origin_ids=len(origins), mechanism_strata=len(strata),
        distinct_graphs=len(triples), languages=dict(collections.Counter(lang for _,lang in ids)),
        domain_rows=dict(domains),
        exact_graph_reuse=[dict(graph=g,origins=sorted(s)) for g,s in sorted(triples.items()) if len(s)>1],
        graph_markers_reuse_pairs=[dict(axes=p,values=g,origins=sorted(s)) for (p,g),s in sorted(pairs.items()) if len(s)>1],
        selected={k:sorted(origins[k]) for k in sorted(selected,key=rank)})
def main():
    a=argparse.ArgumentParser();a.add_argument('public_path',type=Path)
    p=a.parse_args().public_path
    result=audit(metadata(p))
    result['source_sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
    print(json.dumps(result,sort_keys=True,indent=2,ensure_ascii=False))
if __name__=='__main__':
    main()
