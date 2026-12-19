"""Read public story JSONL exports only; compare normalized observations across splits."""
import argparse, collections, hashlib, json, re, unicodedata
from pathlib import Path

def lines(p):
    with p.open(encoding="utf8") as f:
        for s in f: yield json.loads(s)

def norm(s):
    return tuple(re.findall(r"\w+|#", unicodedata.normalize("NFKC",s).casefold().replace("ё","е")))

def mask(s):
    return norm(re.sub(r"\d+","#",s))

def grams(tokens):
    return frozenset(zip(tokens,tokens[1:],tokens[2:]))

def group(items):
    grouped=collections.defaultdict(set)
    for r in items:
        grouped[r["family_id"]].add(r["split"])
    return grouped

def compare(a,b):
    ep={norm(r['observation']) for r in b}
    mp={mask(r['observation']) for r in b}
    A=[(r['case_id'],mask(r['observation'])) for r in a]
    g={grams(v) for v in mp}
    best=(0.0,'')
    for key,n in A:
        q=grams(n)
        for w in g:
            if q&w:
                best=max(best,(len(q&w)/len(q|w),key))
    return {'raw_input_exact':sum(norm(r['observation']) in ep for r in a),
            'numeric_mask_exact':sum(x in mp for _,x in A),'max_jaccard':round(best[0],8),'best_case':best[1]}

def main():
    p=argparse.ArgumentParser()
    p.add_argument('export',type=Path);p.add_argument('--legacy',type=Path)
    a=p.parse_args()
    train,dev=[list(lines(a.export/(s+'.jsonl'))) for s in ('train','validation')]
    summary=dict(by_split={},isolation={},lexical={})
    for label,rows in [('train',train),('validation',dev)]:
        summary['by_split'][label]={'rows':len(rows),'families':len(group(rows)),
            'origins':len({r['provenance']['source_id'] for r in rows}),
            'literal_goal_in_observation':sum(r['target']['intent'] in r['observation'] for r in rows),
            'case_id_unique':len({r['case_id'] for r in rows}),
            'languages':dict(collections.Counter(r['language'] for r in rows)),
            'abstain':sum(r['target']['abstain'] for r in rows)}
    summary['isolation']['shared_families']=sum(len(v)>1 for v in group(train+dev).values())
    summary['lexical']['dev_vs_train']=compare(dev,train)
    if a.legacy:
        old=[r for s in ('train','validation') for r in lines(a.legacy/(s+'.jsonl'))]
        summary['lexical']['new_vs_legacy210']=compare(train+dev,old)
    manifest=json.loads((a.export/'manifest.json').read_bytes())
    for f,m in manifest['files'].items():
        if hashlib.sha256((a.export/f).read_bytes()).hexdigest()!=m['sha256']:
            raise ValueError('export digest mismatch')
    print(json.dumps(summary,ensure_ascii=False,sort_keys=True,indent=2))
if __name__=='__main__':main()
