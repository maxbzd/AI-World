"""Public decision shortcut audit. Never loads a closed corpus."""
import argparse, collections, json, re
from fractions import Fraction as F
from pathlib import Path

def lines(filename):
    with filename.open(encoding="utf8") as file:
        return [json.loads(row) for row in file]

def score(y,p):
    c=collections.Counter(zip(y,p))
    t=c[1,1]+c[1,0]; n=c[0,0]+c[0,1]
    b=(F(c[1,1],t)+F(c[0,0],n))/2 if t and n else None
    return dict(right=c[1,1]+c[0,0], n=len(y), true_positive=c[1,1], true_negative=c[0,0],
                false_positive=c[0,1], false_negative=c[1,0],
                accuracy=round((c[1,1]+c[0,0])/len(y),6), balanced_accuracy=round(float(b),6) if b is not None else None)

def balanced_key(y,p):
    c=collections.Counter(zip(y,p))
    t=c[1,1]+c[1,0]; n=c[0,0]+c[0,1]
    b=(F(c[1,1],t)+F(c[0,0],n))/2 if t and n else F(c[1,1]+c[0,0],len(y))
    return b,c[1,1]+c[0,0]

N_FEATURES={
    "unicode_chars":len, "stripped_chars":lambda s:len(s.strip()),
    "spaces_tokens":lambda s:len(s.split()), "newlines":lambda s:s.count('\n'),
    "digit_chars":lambda s:sum(ch.isdigit() for ch in s),
    "question_marks":lambda s:s.count('?'), "sent_marks":lambda s:sum(s.count(ch) for ch in '.!?…'),
    "quotes":lambda s:sum(s.count(ch) for ch in '«»„“”"'),
    "punctuation":lambda s:sum(s.count(ch) for ch in '.,!?—–…:;«»„“”"()'),
}
def features(rows, func):
    return [func(r['observation']) for r in rows]

def fit(vals,y,dev,dy,categorical=False):
    candidates=[]
    for cutoff in sorted(set(vals)):
        for direction in (0,1):
            if categorical:
                pred=lambda x,c=cutoff,d=direction:(x==c) if not d else (x!=c)
            else:
                pred=lambda x,c=cutoff,d=direction:(x<=c) if not d else (x>c)
            out=[pred(x) for x in vals]
            candidates.append(((*balanced_key(y,out),-direction),cutoff,pred))
    _,c,p=max(candidates,key=lambda x:x[0])  # sorted cutoff order: first wins ties.
    label=next(x[0][2] for x in candidates if x[1]==c and x[2] is p)
    return dict(op=('!=' if label==-1 else '==') if categorical else ('>' if label==-1 else '<='),
                threshold=c, train=score(y,[p(x) for x in vals]),
                validation=score(dy,[p(x) for x in dev]))

def distribution(rows, labels):
    return {label:dict(rows=sum(k==label for k in labels),
        origins=len({row['provenance']['source_id'] for row,k in zip(rows,labels) if k==label}),
        families=len({row['family_id'] for row,k in zip(rows,labels) if k==label})) for label in sorted(set(labels))}

def review(train,dev,train_k,dev_k):
    ti={r['family_id'] for r in train};di={r['family_id'] for r in dev}
    to={r['provenance']['source_id'] for r in train};do={r['provenance']['source_id'] for r in dev}
    mismatch=0
    for r,k in zip(train+dev,train_k+dev_k):
        v=r['target']['abstain']
        mismatch+=type(v) is not bool or v!=(k=='defer')
    z=dict(distribution={"train":distribution(train,train_k),"validation":distribution(dev,dev_k)},
           cross_shared_origins=len(to&do),cross_shared_families=len(ti&di),abstain_mismatch=mismatch,metrics={})
    for label,policy in [('withheld',lambda row,k:k!='act'),('defer',lambda row,k:row['target']['abstain'])]:
        y=[policy(r,k) for r,k in zip(train,train_k)];dy=[policy(r,k) for r,k in zip(dev,dev_k)]
        majority=sum(y)>len(y)/2
        b=dict(fixed_245=score(dy,[len(r['observation'])<=245 for r in dev]),
               majority=score(dy,[majority]*len(dy)),stumps={})
        for key,fn in N_FEATURES.items():
            b['stumps'][key]=fit(features(train,fn),y,features(dev,fn),dy)
        b['stumps']['terminal_punctuation']=fit(features(train,lambda s:s.strip()[-1:]),y,
            features(dev,lambda s:s.strip()[-1:]),dy,True)
        b['pass']=all(val['validation']['balanced_accuracy'] is not None and
            val['validation']['balanced_accuracy']<0.85 for val in b['stumps'].values())
        z['metrics'][label]=b
    return z

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('public_export',type=Path)
    ap.add_argument('public_stories',type=Path)
    ap.add_argument('--gate',action='store_true')
    a=ap.parse_args()
    names=('train','validation')
    items=[lines(a.public_export/(n+'.jsonl')) for n in names]
    source=lines(a.public_stories)
    source_k={r['origin']:r['missing']['kind'] for r in source}
    labels=[]
    for split in items:
        labels.append([source_k[r['provenance']['source_id']] if r['case_id'].endswith('-masked-ru') else 'act' for r in split])
    z=review(*items,*labels)
    print(json.dumps(z,ensure_ascii=False,sort_keys=True,indent=2))
    if a.gate and (z['cross_shared_origins'] or z['cross_shared_families'] or z['abstain_mismatch']
            or any(set(zz)!={'act','ask','check','defer'} for zz in z['distribution'].values())
            or any(not k['pass'] for k in z['metrics'].values())): raise SystemExit(2)
if __name__=='__main__':main()
