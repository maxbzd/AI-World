"""Diagnose the public packet's *limits*. The added contrast pack never enters train/validation."""
from collections import Counter,defaultdict
from pathlib import Path
import hashlib,json,sys
from make import *
def contrast():
    head=(HERE/'contrasts.tsv').read_bytes()
    rows=[line.split('|') for line in head.decode().splitlines() if line and not line.startswith('#')]
    assert all(len(row)==9 for row in rows)
    groups=defaultdict(list);langs=set()
    for group,state,ru,uk,gr,gu,sr,su,cause in rows:
        assert gr.casefold() not in ru.casefold() and gu.casefold() not in uk.casefold()
        assert sr.casefold() not in ru.casefold() and su.casefold() not in uk.casefold()
        groups[group].append((state,ru,uk,gr,gu,sr,su,cause));langs.update((ru,uk))
    assert all(len(v)==2 and {r[0] for r in v}=={'yes','no'} and
        v[0][1]!=v[1][1] and v[0][2]!=v[1][2] and v[0][5]!=v[1][5] and v[0][6]!=v[1][6] and
        v[0][7]==v[1][7] for v in groups.values())
    assert len(langs)==2*len(rows)
    return {'authored_pairs':len(groups),'semantic_states':len(rows),'presentations':len(langs),
            'literal_target_intent_occurrences':0,'source_sha256':sha(head),'training_rows':0,'model_calls':0}
def core():
    denominator=Counter();delta=Counter(); state_axes=defaultdict(set); outputs=defaultdict(set)
    echo=Counter(); n=Counter()
    for s,story in stories().items():
        m=story[0];split='train' if m in TRAIN else 'validation'
        for st,p,t,f,pref in states(s,m):
            c=lambda a,b,d,e: choices(m,a,p,TIMES[b],FUNDS[d],e,(sum(s.encode())+p+a)%3)[:2]
            a=c(st,t,f,pref)
            state_axes[split].add((st,p,t,f,pref));outputs[split].add(a)
            for li in (0,1):
                row,_,_=build(s,story,(st,p,t,f,pref),li);n[split]+=1
                echo[split]+=row['target']['intent'] in row['observation']
            if pref!=0:continue
            for name,other,allowed in [
                ('prefer_money',c(st,t,f,1),True),('more_time',c(st,min(t+1,len(TIMES)-1),f,pref),t<len(TIMES)-1),
                ('more_funds',c(st,t,min(f+1,len(FUNDS)-1),pref),f<len(FUNDS)-1),('next_status',c((st+1)%4,t,f,pref),st<3)]:
                if allowed:denominator[name]+=1;delta[name]+=a!=other
    overlap=lambda d:{'train':len(d['train']),'validation':len(d['validation']),'intersection':len(d['train']&d['validation'])}
    return {'exact_target_intent_in_input_by_split':dict(echo),'split_rows':dict(n),
            'abstract_state_index_overlap':overlap(state_axes),'outcome_route_mask_overlap':overlap(outputs),
            'paired_decision_changes':{k:[delta[k],v] for k,v in denominator.items()},
            'shared_core':'All share a three-option resource/priority solver. Shared index does not mean identical text, and disjoint text does not mean independent task design.'}
if __name__=='__main__':print(json.dumps({'control':contrast(),'core':core()},indent=2,sort_keys=True))

