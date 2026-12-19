"""Exploratory visible formatting/lexical selectors; fit on train, evaluate open development."""
import argparse, collections, json, re
from pathlib import Path
import shortcut as m

def lex(r):
    s=r['observation'].casefold().replace('ё','е')
    # Count visible token and edge categories; train support prevents one-offs.
    w=re.findall(r'[а-яa-z]+',s)
    last=re.split(r'(?<=[.!?…])\s+', s)[-1]
    first=re.split(r'(?<=[.!?…])\s+', s)[0]
    out={('contains',t) for t in w if len(t)>=3}
    out|={('first_sentence',t) for t in re.findall(r'[а-яa-z]+',first) if len(t)>=3}
    out|={('last_sentence',t) for t in re.findall(r'[а-яa-z]+',last) if len(t)>=3}
    return out

def masks(rows):
    return [r['case_id'].endswith('-masked-ru') for r in rows]

def top(train,y,validation,dy):
    support=collections.Counter(w for row in train for w in row)
    categories=('contains','first_sentence','last_sentence')
    out={}
    for cat in categories:
        candidates=[]
        for key in sorted(support):
            if key[0]!=cat or support[key]<6 or len(train)-support[key]<6:continue
            for inv in (False,True):
                t=[(key in v)!=inv for v in train]
                s=m.balanced_key(y,t)
                candidates.append(((*s,not inv),key,inv))
        if not candidates:
            continue
        _,k,inv=max(candidates,key=lambda e:e[0])
        out[cat]=dict(cue=k[1],invert=inv,support=support[k],train=m.score(y,[(k in v)!=inv for v in train]),validation=m.score(dy,[(k in v)!=inv for v in validation]))
    return out

def main():
    p=argparse.ArgumentParser();p.add_argument('export',type=Path);p.add_argument('--renderings',type=Path);p.add_argument('--common-legacy-dev',type=Path);a=p.parse_args()
    train,dev=[m.lines(a.export/(name+'.jsonl')) for name in ('train','validation')]
    yo=masks(train);dy=masks(dev)
    z={'selected_lexical_cues':top([lex(r) for r in train],yo,[lex(r) for r in dev],dy)}
    if a.renderings:
        data=json.loads(a.renderings.read_bytes())
        def position(row):
            story,view,_=row['case_id'].removeprefix('s1000-').rsplit('-',2)
            spec=data[story]
            pos=spec['positions'][('a','b','masked').index(view)]
            return 'start' if pos==0 else 'end' if pos==len(spec['parts']) else 'middle'
        z['author_markup_position_oracle']=m.fit(list(map(position,train)),yo,list(map(position,dev)),dy,True)
    if a.common_legacy_dev:
        old={r['case_id'] for r in m.lines(a.common_legacy_dev)}
        lookup=[r for r in dev if r['case_id'] in old]
        z['legacy_cutoff_matched_dev']=m.score(masks(lookup),[len(r['observation'])<=245 for r in lookup])
    print(json.dumps(z,ensure_ascii=False,sort_keys=True,indent=2))
if __name__=='__main__': main()
