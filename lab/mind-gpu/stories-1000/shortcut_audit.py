"""Open corpus-only diagnostics; train-fitted classifiers see input shape, not content."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

SPLITS=("train","validation")
FEATURES={
    "unicode_chars":len,
    "words":lambda s:len(s.split()),
    "sentence_closers":lambda s:len(re.findall(r"[.?!]+",s)),
    "first_clause_chars":lambda s:len(re.split(r"[.!?;:]",s,1)[0]),
    "last_clause_chars":lambda s:len(re.split(r"[.!?;:]",s.rstrip(".!?;:"))[-1]),
    "max_clause_chars":lambda s:max(map(len,re.split(r"[.!?;:]",s))),
    "clauses":lambda s:len(re.findall(r"[.!?;:]+",s)),
}

def read_packet(root):
    return {s:[json.loads(line) for line in (root/(s+".jsonl")).read_text(encoding="utf8").splitlines()]
            for s in SPLITS}

def truth(row):
    return row["case_id"].endswith("-masked-ru")

def correct(rows,predict):
    return sum(truth(r)==predict(r["observation"]) for r in rows)

def reading(rows,predict):
    a=Counter((truth(r),predict(r["observation"])) for r in rows)
    m,n=sum(truth(r) for r in rows),sum(not truth(r) for r in rows)
    return {"correct":a[False,False]+a[True,True],"total":m+n,
            "masked_recall":[a[True,True],m],"evidenced_recall":[a[False,False],n]}

def choose(train,feature):
    vals=sorted({feature(r["observation"]) for r in train})
    # Preference for the negative constant, then <=, then >= and smallest observed threshold.
    candidates=[("constant",None,lambda _:False)]
    for k in vals:
        candidates.append(("<=",k,lambda x,k=k:feature(x)<=k))
    for k in vals:
        candidates.append((">=",k,lambda x,k=k:feature(x)>=k))
    return max(candidates,key=lambda v:correct(train,v[2]))

def report(packet):
    train=packet["train"]
    fit={}
    for n,f in FEATURES.items():
        direct,v,p=choose(train,f)
        fit[n]={"op":direct,"threshold":v,**{s:reading(packet[s],p) for s in SPLITS}}
    # Pick feature and direction by training accuracy, before dev scoring.
    best=max(fit,key=lambda n:fit[n]["train"]["correct"])
    return {"features":fit,"best_by_train":best,
            "always_evidenced":{s:reading(packet[s],lambda _:False) for s in SPLITS},
            "literal_245":{s:reading(packet[s],lambda x:len(x)<=245) for s in SPLITS},
            "true_defer":{s:sum(r["target"]["abstain"] for r in packet[s]) for s in SPLITS}}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("exported_open_directory",type=Path)
    print(json.dumps(report(read_packet(p.parse_args().exported_open_directory)),sort_keys=True,ensure_ascii=False,indent=2))
